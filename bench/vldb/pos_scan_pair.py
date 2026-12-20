#!/usr/bin/env python3
"""Pair independent POS scan probes over one immutable physical store."""

import argparse
import csv
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def scan(probe, store, limit):
    env = dict(os.environ, TRIPLELIGHT_TRACE_BLOCK_CACHE="1", TL_POS_COALESCE_BYTES=str(limit))
    with tempfile.TemporaryFile("w+t") as output:
        with subprocess.Popen([probe, *([store] * 4)], env=env, stdout=output) as child:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
            if child.returncode:
                raise RuntimeError(f"POS probe failed with {child.returncode}")
        output.seek(0)
        rows = list(csv.DictReader(output))
    peak = usage.ru_maxrss if sys.platform == "darwin" else 1024 * usage.ru_maxrss
    if len(rows) != 8:
        raise ValueError("expected four pairs of first and repeat scans")
    return peak, rows


def schedule():
    for block in range(3):
        for position, arm in enumerate("ABBABAAB"):
            for limit in ([0, 128] if (position + block) % 2 == 0 else [128, 0]):
                yield block, position, arm, limit


def run(args):
    writer = csv.writer(sys.stdout, lineterminator="\n")
    hashes = {arm: hashlib.sha256(path.read_bytes()).hexdigest() for arm, path in args.probes.items()}
    heading = False
    digest = None
    expected = {}
    for block, position, arm, limit in schedule():
        peak, results = scan(args.probes[arm], args.store, limit)
        if not heading:
            writer.writerow(["label", "block", "position", "arm", "limit", "probe_sha256",
                             "peak_rss_bytes", *results[0]])
            heading = True
        for i, row in enumerate(results):
            writer.writerow([args.label, block, position, arm, limit, hashes[arm], peak, *row.values()])
            if (int(row["store"]), int(row["pass"])) != divmod(i, 2):
                raise ValueError("unexpected scan order")
            digest = digest or row["sha256"]
            if row["sha256"] != digest:
                raise ValueError("ordered POS answer digest changed")
            counts = tuple(row[k] for k in ["rows", "pos_reads", "pos_bytes", "osp_reads", "osp_bytes"])
            if expected.setdefault((limit, i % 2), counts) != counts:
                raise ValueError("requested payload bytes or calls changed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("--label", required=True)
    args = parser.parse_args()
    args.probes = {"A": args.before, "B": args.after}
    run(args)


if __name__ == "__main__":
    main()
