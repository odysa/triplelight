"""Separate end-to-end loopback drains and the two embedded Rust interfaces."""
from http.client import HTTPException
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from inputs import canonical, digest, server
from process import classify, rss, run

SPARQL_JSON = "application/sparql-results+json"


def answer(body, reference):
    count, checksum = signature = canonical(body, reference["ordered"])
    sample = dict(typed=signature, raw=digest(body), size=len(body))
    if reference["status"] != "ok":
        return dict(sample, status="no_reference")
    if [count, checksum] == reference["typed"]:
        return dict(sample, status="completed")
    if reference["ordered"]:
        sample["bag"] = canonical(body, False)
    return dict(sample, status="wrong")


def grid(config):
    return {key: [{"status": "blocked"} for _ in range(config["warm"] + 2)]
            for key in config["references"]}


def passes(config):
    # The Rust driver's paired protocol exports every answer, including
    # repeated results. Repeat each request within a pass for warm timings.
    count = config["warm"] + 2
    if count % 2:
        raise ValueError("need an even number of calls for two passes")
    return count // 2


def http(binary, directory, out, queries, config):
    session = server(binary, directory, True, plan_log=None, cache_mib=config["cache_mib"])
    return drain_http(session, out, queries, config)


def http_failure(error, log):
    message = repr(error).encode()
    if isinstance(error, urllib.error.HTTPError):
        try:
            with error:
                message += b"\n" + error.read()
        except (OSError, HTTPException) as read_error:
            message += b"\n" + repr(read_error).encode()
    log.write(message + b"\n")
    if isinstance(error, TimeoutError) or getattr(error, "code", None) in (408, 504):
        return "timeout"
    return classify(message.decode(errors="replace"))


def sparql_request(url, query, accept):
    return urllib.request.Request(url, data=urllib.parse.urlencode({"query": query}).encode(),
                                  headers={"Accept": accept})


def drain_http(session, out, queries, config, *, accept=SPARQL_JSON):
    """One timed request loop for any local (URL, pid) server context."""
    result = grid(config)
    details = dict(queries=result, sampled_rss=0)
    start_open = time.perf_counter_ns()
    with (out / "http.err").open("w+b") as log:
        try:
            with session as (url, pid):
                details["ready_ns"] = time.perf_counter_ns() - start_open
                seen = {key: {} for key in queries}
                half = passes(config)
                for turn in range(2):
                    for key, query in queries.items():
                        req = sparql_request(url, query, accept)
                        cache = seen[key]
                        for i in range(turn * half, (turn + 1) * half):
                            start = time.perf_counter_ns()
                            try:
                                with urllib.request.urlopen(req, timeout=config["timeout_s"]) as resp:
                                    body = resp.read()
                                ns = time.perf_counter_ns() - start
                                wire = digest(body)
                                if wire not in cache:
                                    checked = answer(body, config["references"][key])
                                    if checked["status"] != "completed":
                                        (out / f"{key}-{i}.json").write_bytes(body)
                                    cache[wire] = checked
                                result[key][i] = dict(cache[wire], ns=ns)
                                del body
                            except (OSError, ValueError, KeyError, TypeError, HTTPException) as e:
                                state = http_failure(e, log)
                                result[key][i] = dict(status=state, elapsed_ns=time.perf_counter_ns() - start)
                                # The server could still be executing a timed-out request.
                                if state == "timeout":
                                    return details
                        details["sampled_rss"] = max(details["sampled_rss"], rss(pid))
        except (RuntimeError, OSError, ValueError, subprocess.SubprocessError, StopIteration) as e:
            log.write(repr(e).encode())
            details["status"] = classify(str(e))
    return details


def embedded(binary, directory, out, requests, mode, config):
    result = grid(config)
    queries = list(config["references"])
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        root, files = Path(tmp) / "db", Path(tmp) / "answers"
        shutil.copytree(directory, root / "base-0")
        (root / "CURRENT").write_text("base-0\n")
        half = passes(config)
        proc = run([binary, root, mode, "passes", files,
                    *(requests / (key + ".rq") for key in queries for _ in range(half))], out / "proc", config["batch_timeout_s"])
        cache = {key: {} for key in queries}
        for line_no, line in enumerate((out / "proc.out").read_text().splitlines()):
            idx, turn, count, elapsed, drop = map(int, line.split())
            if (turn, idx) != divmod(line_no, half * len(queries)) or turn > 1:
                raise ValueError("bad native sequence")
            ordinal, offset = divmod(idx, half)
            key, sample = queries[ordinal], turn * half + offset
            path = files / f"{idx}-{turn}.json"
            if not path.is_file():
                result[key][sample] = dict(status="unverified", ns=elapsed)
                continue
            body = path.read_bytes()
            wire = digest(body)
            if wire not in cache[key]:
                cache[key][wire] = answer(body, config["references"][key])
                if cache[key][wire]["status"] != "completed":
                    shutil.copyfile(path, out / path.name)
            check = cache[key][wire]
            if count != check["typed"][0]:
                raise ValueError("native row count disagrees with serialized answer")
            result[key][sample] = dict(check, ns=elapsed, drop_ns=drop, rows=count)
            del body
        message = (out / "proc.err").read_text(errors="replace")
        setup = re.search(r"open and statistics in (\S+)", message)
        proc["ready"] = setup[1] if setup else None
        proc["side_files"] = {str(p.relative_to(root)): p.stat().st_size for p in root.rglob("*")
                              if p.is_file() and "base-0" not in p.relative_to(root).parts}
        for sample in (s for requests in result.values() for s in requests if s["status"] == "blocked"):
            sample["status"] = proc["status"] if proc["status"] != "ok" else "error"
            break
    return dict(proc, queries=result)
