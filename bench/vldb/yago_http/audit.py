"""Reconstruct all assignments and validate the retained HTTP entities outside service timing."""

from collections import Counter
from contextlib import contextmanager
import gzip
from hashlib import sha256
import json
import re

from local_engines import CONFIG, JARS, QLEVER, TIMEOUT
from local_meter import ADMISSION, RESERVE, STOP
from protocol import FROZEN, RELEASES, names, policy, registered, require, schedule, typed
from peers import BODY_LIMIT, REQUEST_SECONDS, parse, sha, uint
from worker import http_status

VERIFIED = {"ok", "count_representation", "mismatch"}
BODY = VERIFIED | {"invalid_answer", "http_error", "wrong_mime"}
NO_BODY = {"transport_error", "timeout", "oversized", "unattempted", "cache_error"}
MAX_LEDGER = 64 << 20


def from_run(root):
    records = list(map(parse, (root / "raw.jsonl").read_bytes().splitlines()))
    bodies = {}
    for file in (root / "bodies").iterdir():
        require(sha(file.name) and file.stat().st_size <= BODY_LIMIT, "bad body filename or size")
        bodies[file.name] = file.read_bytes().decode("utf-8")
    return {"events": records, "bodies": bodies}


def archive(data, path):
    # The public archive covers these two licensed YAGO projections only.
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    require(len(payload) <= MAX_LEDGER, "unexpected archive size")
    with path.open("xb") as output:
        with gzip.GzipFile(fileobj=output, filename="", mode="wb", mtime=0) as sink:
            sink.write(payload)


def unpack(path):
    with gzip.open(path, "rb") as stream:
        raw = stream.read(MAX_LEDGER + 1)
    require(len(raw) <= MAX_LEDGER, "oversized archive")
    return parse(raw)


def verify_header(row):
    expected = dict(format="yago-local-http-v1", panel=FROZEN, policy=policy(),
                    body_limit=BODY_LIMIT, query_seconds=TIMEOUT, drain_seconds=REQUEST_SECONDS,
                    reserve=RESERVE, admission=ADMISSION, stop=STOP)
    require(all(row[k] == v for k, v in expected.items()) and sha(row["boot"])
            and re.fullmatch("[a-f0-9]{40}", row["driver"]), "different protocol")
    tools = row["tools"]
    require(tools["fuseki"]["jars"] == JARS and tools["qlever"] == dict(image=QLEVER, config=CONFIG),
            "external subject pin")
    for subject, revision in RELEASES.items():
        require(tools[subject]["revision"] == revision and sha(tools[subject]["sha256"]), "release pin")


def verify_resources(metrics, subject, complete):
    if not complete:
        return
    store = metrics["store"]
    require(all(uint(store[k], 1) for k in ("logical", "allocated", "files")), "empty store")
    for key in ("load", "statistics") if subject == "fuseki" else ("load",):
        stats = metrics[key]
        require(stats["exit"] == 0 and uint(stats["peak_rss"], 1) and uint(stats["elapsed_ns"], 1),
                "failed build")
    if subject in RELEASES:
        files = metrics["snapshot"]
        require(set(files) == {"MANIFEST", "dictionary.unified", "spo", "pos", "osp", "pso"}
                and all(sha(f["sha256"]) for f in files.values())
                and sum(f["bytes"] for f in files.values()) == store["logical"], "incomplete snapshot")
    if subject == "qlever":
        require(uint(metrics["load"]["cgroup_peak"], 1), "no QLever peak")
    meter(metrics["scratch"], store["allocated"])


def meter(row, minimum):
    require(row["interval_ms"] == 50 and uint(row["samples"], 2) and row["free_min"] >= STOP and
            row["allocated"] >= minimum and 0 <= row["temporary"] <= row["allocated"], "invalid space sample")


def response(row, spec, bodies, cache):
    status = row["status"]
    require(status in BODY | NO_BODY, "unknown status")
    qlever = row["subject"] == "qlever"
    if status in {"unattempted", "cache_error"}:
        require("wire_sha256" not in row and "typed" not in row and "ns" not in row, "phantom response")
        require(row.get("cause") if status == "unattempted" else qlever, "missing cause")
        return
    require(uint(row["ns"], 1), "missing service time")
    if qlever:
        require("num-results-unpinned" in row["cache"] and
                all(uint(v) and not v for v in row["cache"].values()), "dirty result cache")
    else:
        require(row["cache"] is None, "unexpected cache command")
    if status in NO_BODY:
        require("wire_sha256" not in row and "typed" not in row, "partial body credited")
        return
    wire = row["wire_sha256"]
    body = bodies[wire].encode()
    require(len(body) == row["bytes"] <= BODY_LIMIT and sha256(body).hexdigest() == wire, "wrong HTTP entity")
    require(uint(row["code"], 100) and row["code"] < 600 and
            (row["code"] == 200) == (status != "http_error"), "wrong status code")
    if status in VERIFIED | {"invalid_answer"}:
        key = wire, spec["sha256"] if "sha256" in spec else tuple(spec["typed"]), qlever
        if key not in cache:
            cache[key] = typed(body, spec, qlever)
        proof = cache[key]
        require(proof["status"] == status and proof.get("typed") == row.get("typed"), "typed result changed")
    else:
        require("typed" not in row, "non-JSON credited")
        if status == "http_error" and row["subject"] in RELEASES:
            require(row["reason"] == http_status(row["code"], body), "HTTP failure changed")


def segment(take, tag, good, build, specs, bodies, cache):
    take("start", **tag)
    rows = []
    counts, elapsed = Counter(), Counter()
    stopped = not good
    for rank, (phase, key) in enumerate(schedule(specs)):
        row = take("answer", **tag, rank=rank, phase=phase, label=key)
        response(row, specs[key], bodies, cache)
        rows.append(row)
        status = row["status"]
        require(not stopped or status == "unattempted", "request after abort")
        stopped |= status in {"timeout", "cache_error", "unattempted"}
        counts[status] += 1
        elapsed[phase] += row.get("ns", 0)
    finish = take("finish", **tag)
    require(counts == finish["counts"] and (not stopped or finish["blocked"]), "lost failure")
    scratch = take("meter", **tag)["scratch"]
    if not finish["blocked"]:
        stats = finish["stats"]
        meter(scratch, build["metrics"]["store"]["allocated"])
        require(uint(stats["startup_ns"], 1) and uint(stats["elapsed_ns"], 1) and
                uint(stats["cgroup_peak" if tag["subject"] == "qlever" else "peak_rss"], 1), "server usage")
        windows = finish["windows_ns"]
        require(set(windows) == set(elapsed) and all(windows[p] >= t for p, t in elapsed.items())
                and sum(windows.values()) <= stats["elapsed_ns"], "impossible service window")
    return rows, finish


@contextmanager
def replay(data):
    """Consume in schedule order. Reject missing slots, duplicates, partial windows or unmatched bodies."""
    events, bodies = data["events"], data["bodies"]
    it = iter(events)
    last = 0

    def take(event, **fields):
        nonlocal last
        row = next(it, {})
        require(row.get("event") == event and all(row.get(k) == v for k, v in fields.items()), "schedule drift")
        if "epoch_ns" in row:
            require(row["epoch_ns"] >= last, "clock reverted")
            last = row["epoch_ns"]
        return row

    header = take("header")
    last = header["start_ns"]
    yield header, take
    end = take("complete", boot=header["boot"])
    require(end["end_ns"] >= last and next(it, None) is None, "incomplete or duplicate run")
    require(set(bodies) == {r["wire_sha256"] for r in events if "wire_sha256" in r}, "orphan body")


def audit(data):
    bodies = data["bodies"]
    with replay(data) as (header, take):
        verify_header(header)
        cache = {}
        for scale in FROZEN:
            _, specs, _ = registered(scale)
            for subject in names(scale):
                identity = dict(scale=scale, subject=subject)
                build = take("build", **identity)
                good = build["blocked"] is None
                verify_resources(build["metrics"], subject, good)
                for arm in names(scale, subject):
                    tag = dict(identity, arm=arm)
                    segment(take, tag, good, build, specs, bodies, cache)
    return data["events"]
