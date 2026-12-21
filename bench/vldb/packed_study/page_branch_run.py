#!/usr/bin/env python3
"""Bounded offline search over exactly six control journals and frozen prices."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
from struct import pack
import subprocess
import time

from check_page_transfer import RESULTS
from page_branch_check import ARMS, CENSORED, baseline, check, replay
from page_cut_check import decode
from page_cut_run import samples
from pos_stream import digest, host
from stream_certificate import require

LIMIT = 1 << 20
ROOT = Path(__file__).resolve().parent
VERSION = "pos-page-branch-v1"


def worker_digest():
    source = sha256()
    for filename in ("page_branch.rs", "page_branch/dual.rs", "page_branch/search.rs"):
        source.update((ROOT/filename).read_bytes())
    return source.hexdigest()


def cases():
    for spec, trace, _ in samples():
        name, staged = spec["name"], spec["staged"]
        source = (RESULTS/"vldb-pos-page-cut-v1"/(name+".json.gz")).read_bytes()
        record = json.loads(gzip.decompress(source))
        require(record["spec"] == spec and record["run"]["status"] == 0,
                "different price source")
        points = decode(record["run"]["raw"], trace, staged, spec["prior"], spec["feasible"])
        page = points["pages"]
        require(page["price"] == 0, "unsupported vacancy dimension")
        initial = replay(trace, staged, baseline(trace))
        require(initial["pairs"] == spec["feasible"], "different staged comparator")
        prefix = b"".join(pack("<IHQ", t, n-36, page["cuts"][t]) for t,n in
                          zip(trace.arrival, trace.sizes, strict=True))
        params = dict(version=VERSION, name=name, graph=spec["graph"], labels=spec["labels"],
                      staged=staged, frames=spec["frames"], upper=spec["feasible"],
                      score=page["value"], lower=page["lower"], source_sha256=worker_digest(),
                      previous_sha256=digest(source), input_sha256=digest(prefix))
        yield params, trace, initial, prefix


def measure(executable, params, data, seconds):
    args = [params[k] for k in ("frames", "staged", "upper", "lower", "score")]
    identity = host()

    def bounded():
        signal.alarm(seconds)

    start = time.monotonic_ns()
    with subprocess.Popen([executable, *map(str, args)], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, preexec_fn=bounded) as proc:
        try:
            proc.stdin.write(data)
            proc.stdin.close()
        except BrokenPipeError:
            pass
        raw = proc.stdout.read(LIMIT+1)
        if len(raw) > LIMIT:
            proc.kill()
        _, status, usage = os.wait4(proc.pid, 0)
        proc.returncode = os.waitstatus_to_exitcode(status)
    scale = 1 if identity["system"] == "Darwin" else 1024
    return dict(wall_ns=time.monotonic_ns()-start, cpu_s=usage.ru_utime+usage.ru_stime,
                peak_rss_bytes=scale*usage.ru_maxrss, status=proc.returncode,
                raw=raw.decode("ascii", "replace"), host=identity,
                binary_sha256=digest(executable.read_bytes()), timeout_s=seconds)


def run(directory, executable=None):
    if executable:
        directory.mkdir()
    until = time.monotonic()+1800
    records = {}
    failed = {}
    for params, trace, initial, data in cases():
        name = params["name"]
        target = directory/(name+".json.gz")
        if executable:
            seconds = min(90, int(until-time.monotonic()))
            stats = os.statvfs(directory)
            if seconds < 1:
                observed = dict(failure="campaign time cap")
            elif stats.f_bavail*stats.f_frsize < 15 << 30:
                observed = dict(failure="free space guard")
            else:
                observed = measure(executable, params, data, seconds)
            raw = json.dumps(dict(params=params, run=observed), separators=(",", ":")).encode()
            with target.open("xb") as output:
                output.write(gzip.compress(raw, mtime=0))
        else:
            archived = json.loads(gzip.decompress(target.read_bytes()))
            require(archived["params"] == params, "mismatched control")
            observed = archived["run"]
        if "failure" in observed or observed["status"] != 0 or len(observed["raw"]) > LIMIT:
            failed[name] = observed.get("failure", observed.get("status"))
            print("failed", name, failed[name], flush=True)
            continue
        require(0 < observed["timeout_s"] <= 90 and observed["peak_rss_bytes"] > 0,
                "bad worker receipt")
        result = check(observed["raw"], trace, params["staged"], params["lower"],
                       params["score"], initial)
        records[name] = result
        print(name, result["initial"]["pairs"], result["best"], result["certified"], flush=True)
    require(not failed and len(records) == 60, "incomplete campaign "+str(failed))
    return records


def aggregate(records):
    report = {}
    for rule in ("direct", "staged"):
        rows = [v for k, v in records.items() if k.endswith("."+rule)]
        values = {}
        for mode in ARMS:
            counts = Counter()
            for row in rows:
                model = row["trials"][mode]
                counts.update({k: model[k] for k in ("pairs", "nodes", "events", "options",
                                                      "pressure", "improvements", "staged_bytes")})
                counts["improved_cases"] += int(model["pairs"] < row["initial"]["pairs"])
                counts["censored"] += int(model["status"] in CENSORED)
                counts[model["status"]] += 1
            values[mode] = dict(counts)
        report[rule] = dict(trials=values, cases=len(rows), exact=sum(r["certified"] for r in rows),
                            initial=sum(r["initial"]["pairs"] for r in rows),
                            known=sum(r["lower"] for r in rows),
                            certified=sum(r["best"] if r["certified"] else r["lower"] for r in rows),
                            best=sum(r["best"] for r in rows))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--record", type=Path, metavar="WORKER")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    results = run(args.directory, args.record)
    report = dict(summary=aggregate(results), controls=results)
    path = args.directory/"certificate.json.gz"
    if args.record:
        with path.open("xb") as out:
            out.write(gzip.compress(json.dumps(report, separators=(",", ":")).encode(), mtime=0))
    else:
        require(report == json.loads(gzip.decompress(path.read_bytes())), "changed branch results")
    print(json.dumps(report["summary"], indent=2))
