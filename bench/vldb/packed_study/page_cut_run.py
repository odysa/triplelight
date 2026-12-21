#!/usr/bin/env python3
"""Replay six frozen journals through the standalone simultaneous-price worker."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
from struct import pack
import subprocess
import time

from check_page_transfer import RESULTS
from frame_transfer import MASK, PRICES, load, widths
from output_schedule import Trace
from page_cut_check import MODES, decode, verify
from page_forecast import parse
from pos_stream import CONTROLS, digest, host
from stream_certificate import require

ROOT = Path(__file__).resolve().parent
LOG_LIMIT = 1 << 20
VERSION = "pos-page-cut-v1"
NAMES = ("inline", *PRICES)


def source_digest():
    result = sha256()
    for file in ("page_cut.rs", "page_cut/residue.rs", "page_cut/partition.rs"):
        result.update((ROOT/file).read_bytes())
    return result.hexdigest()


def samples():
    base = RESULTS/"vldb-pos-frame-transfer-v1"
    old = json.loads((base/"summary.json").read_bytes())
    for graph in CONTROLS:
        directory = RESULTS/"vldb-pos-journal-v1"/graph
        prices = json.loads(gzip.decompress((base/(graph+".json.gz")).read_bytes()))["prices"]
        data = parse(prices["raw"], prices["rows"])
        frames, order, masks, journal = load(directory/"frames.gz", prices["rows"])
        require(journal["raw"]["sha256"] == prices["input_sha256"], "changed source")
        groups = {}
        for bit, name in enumerate(NAMES, start=-1):
            signature = tuple(m for m in sorted(masks) if bit >= 0 and (m >> bit) & 1)
            groups.setdefault(signature, []).append(name)
        for names in groups.values():
            chosen = names[0]
            upper = old[graph][chosen]["feasible"]
            bodies = widths(frames, NAMES.index(chosen)-1)
            arrival = tuple(f & MASK for f in frames)
            trace = Trace(arrival, tuple(b+36 for b in bodies))
            encoded = b"".join(pack("<IH", t, b) for t, b in zip(arrival, bodies, strict=True))
            require(len(encoded) == 6*len(order) and 0 < len(order) <= 8192, "oversized control")
            for staged, mode in enumerate(("direct", "staged")):
                tag = f"{graph}.{chosen}.{mode}"
                prior = data[chosen][0, staged]
                require(all(data[name][0, staged] == prior and old[graph][name]["feasible"] == upper
                            for name in names), "different matched controls")
                spec = dict(name=tag, graph=graph, version=VERSION, labels=names, staged=staged,
                            input_sha256=digest(encoded), source_sha256=source_digest(),
                            journal_sha256=prices["input_sha256"], frames=len(order), feasible=upper,
                            prior=prior)
                yield spec, trace, encoded


def measure(executable, spec, encoded):
    argv = [spec["frames"], spec["staged"], spec["feasible"], spec["prior"]["price"]]
    identity = host()
    start = time.monotonic_ns()
    with subprocess.Popen([executable, *map(str, argv)], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
        try:
            child.stdin.write(encoded)
            child.stdin.close()
        except BrokenPipeError:
            pass
        raw = child.stdout.read(LOG_LIMIT+1)
        if len(raw) > LOG_LIMIT:
            child.kill()
        _, status, usage = os.wait4(child.pid, 0)
        child.returncode = os.waitstatus_to_exitcode(status)
    scale = 1 if identity["system"] == "Darwin" else 1024
    return dict(wall_ns=time.monotonic_ns()-start, cpu_s=usage.ru_utime+usage.ru_stime,
                peak_rss_bytes=usage.ru_maxrss*scale, status=child.returncode,
                raw=raw.decode("ascii", "replace"), host=identity,
                binary_sha256=digest(executable.read_bytes()))


def campaign(directory, executable=None, full=False):
    if executable:
        directory.mkdir()
    summary = {}
    for spec, trace, data in samples():
        tag = spec["name"]
        path = directory/(tag+".json.gz")
        if executable:
            measured = measure(executable, spec, data)
            event = dict(spec=spec, run=measured)
            source = json.dumps(event, separators=(",", ":")).encode()
            with path.open("xb") as target:
                target.write(gzip.compress(source, mtime=0))
        else:
            event = json.loads(gzip.decompress(path.read_bytes()))
            require(event["spec"] == spec, "changed control input")
            measured = event["run"]
        require(measured["status"] == 0 and len(measured["raw"]) <= LOG_LIMIT
                and measured["peak_rss_bytes"] > 0 and measured["wall_ns"] > 0,
                "failed worker "+tag)
        modes = decode(measured["raw"], trace, spec["staged"], spec["prior"], spec["feasible"])
        work = 0
        if full:
            work = verify(trace, spec["staged"], modes)
        lower = {m: v["lower"] for m, v in modes.items()}
        summary[tag] = dict(labels=spec["labels"], prior=spec["prior"]["lower"],
                            feasible=spec["feasible"], **lower, strongest=max(lower.values()),
                            steps=sum(m["steps"] for m in modes.values()),
                            evaluations=sum(m["work"] for m in modes.values()),
                            independent_intervals=work)
        print(tag, "checked", work, flush=True)
    require(len(summary) == 60, "wrong number of distinct controls")
    return summary


def aggregate(summary):
    totals = {}
    for name in ("direct", "staged"):
        rows = [v for key, v in summary.items() if key.endswith("."+name)]
        sums = Counter()
        for row in rows:
            sums.update({k: v for k, v in row.items() if k != "labels"})
            sums["closed"] += int(row["strongest"] == row["feasible"])
            sums["labels"] += len(row["labels"])
            sums["count"] += 1
            for m in MODES:
                sums[m+"_below_prior"] += int(row[m] < row["prior"])
        totals[name] = dict(sums)
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--record", type=Path, metavar="WORKER")
    action.add_argument("--seal", action="store_true")
    action.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    rows = campaign(args.directory, args.record, not args.record)
    totals = aggregate(rows)
    print(json.dumps(totals, indent=2))
    report = dict(summary=totals, controls=rows)
    target = args.directory/"certificate.json"
    if args.seal:
        with target.open("x") as output:
            json.dump(report, output, indent=2)
    elif args.verify:
        require(report == json.loads(target.read_bytes()), "changed control results")
