#!/usr/bin/env python3
"""Check the Rust allocator against full DP curves and measure incremental RSS."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile

if __package__:
    from .pos_pareto import RATES, allocations, load
    from .verify_frames import check
else:
    from pos_pareto import RATES, allocations, load
    from verify_frames import check


TEST = "disk_index::balance::calls::tests::replay_call_allocations"
SIZES = (1024, 65536, 1048576, (1_253_567_798 + 255) // 256)


def fixture(path, menus, rate):
    _, levels, costs, gaps, _ = allocations(menus, rate)
    with path.open("wb") as output:
        output.write(struct.pack("<Q", len(menus)))
        for level in levels:
            a, b, c = (choice.cost(rate) for choice in level)
            output.write(struct.pack("<QQ", a - b, b - c))
        for value in costs:
            output.write(struct.pack("<Q", costs[0] - value))
    return dict(sampled=len(menus), unsupported=sum(g > 0 for g in gaps),
                fixture_sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def replay(binary, path, mode, size):
    env = {**os.environ, "TL_CALL_CONTROL": mode, "TL_CALL_SAMPLE": str(path),
           "TL_CALL_FRAMES": str(size), "RUST_TEST_THREADS": "1"}
    with TemporaryFile(mode="w+t") as output, subprocess.Popen(
        [binary, "--ignored", "--exact", TEST, "--nocapture"],
        env=env, stdout=output, stderr=subprocess.STDOUT,
    ) as proc:
        _, status, usage = os.wait4(proc.pid, 0)
        proc.returncode = os.waitstatus_to_exitcode(status)
        output.seek(0)
        log = output.read()
        check(proc.returncode == 0 and "1 passed" in log, log)
    record, = [line.split("TL_CALL_RESULT ")[1] for line in log.splitlines() if "TL_CALL_RESULT " in line]
    n, verified, units, nanos = map(int, record.split())
    check(n == size and verified == (2 * size + 1 if mode == "verify" else 0), "incomplete replay")
    return dict(verified=verified, slots=units, elapsed_ns=nanos, user_s=usage.ru_utime,
                sys_s=usage.ru_stime, peak_rss_bytes=usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024))


def plans(size):
    # Compare identical initialized directories, including the same fixture file.
    for block, pair in enumerate([("directory", "assign"), ("assign", "directory")]):
        for sequence, mode in enumerate(pair + pair[::-1]):
            yield dict(size=size, block=block, sequence=sequence, mode=mode)


def run(args, path):
    with args.binary.open("rb") as binary:
        probe = hashlib.file_digest(binary, "sha256").hexdigest()
    failures = 0
    samples = load(args.options)
    if args.mode in ("memory", "all"):
        check(("wd", "all") in samples, "memory control requires WDBench adaptive menus")
    for (suite, codec), menus in samples.items():
        for rate in RATES:
            jobs = []
            if args.mode in ("verify", "all"):
                jobs.append(dict(size=len(menus), mode="verify"))
            if args.mode in ("memory", "all") and (suite, codec, rate) == ("wd", "all", 1000):
                jobs.extend(job for size in args.sizes for job in plans(size))
            if not jobs:
                continue
            info = fixture(path, list(menus.values()), rate)
            for job in jobs:
                result = dict(probe_sha256=probe, suite=suite, codec=codec, rate=rate, **info, **job)
                try:
                    result.update(replay(args.binary, path, job["mode"], job["size"]), status="ok")
                except (ValueError, OSError) as error:
                    result.update(status="failed", error=str(error))
                    failures += 1
                print(json.dumps(result), flush=True)
    return int(failures > 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, help="triplelight-storage release library test executable")
    parser.add_argument("options", type=Path, help="verified POS options CSV or CSV.gz")
    parser.add_argument("--mode", choices=("verify", "memory", "all"), default="all")
    parser.add_argument("--sizes", type=int, nargs="+", default=SIZES)
    args = parser.parse_args()
    if not all(1 <= n < 2**32 for n in args.sizes):
        parser.error("frame counts must be positive 32-bit integers")
    with TemporaryDirectory() as tmp:
        return run(args, Path(tmp) / "sample")


if __name__ == "__main__":
    sys.exit(main())
