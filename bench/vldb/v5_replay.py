#!/usr/bin/env python3
"""Pair the original V5 implementation with the current V5 path on identical rows."""

import argparse
from contextlib import ExitStack
import csv
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

if __package__:
    from .verify_frames import BLOCK, Index, check
else:
    from verify_frames import BLOCK, Index, check


HERE = Path(__file__).resolve().parent
CODEC = HERE.parents[1] / "crates/triplelight-storage/src/block_codec"
ARMS = ["before", "after", "after", "before", "after", "before", "before", "after"]


def sha(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def positions(full, limit):
    """The same rank strata as adaptive_bench.rs, including 64-bit wraparound."""
    seed = 44
    n = min(full, limit)
    for i in range(n):
        seed ^= (seed << 13) & 0xFFFFFFFFFFFFFFFF
        seed ^= seed >> 7
        seed ^= (seed << 17) & 0xFFFFFFFFFFFFFFFF
        start = i * full // n
        end = (i + 1) * full // n
        yield start + seed % (end - start)


def extract(path, output, limit):
    with ExitStack() as stack, output.open("wb") as dest:
        index = Index(path, stack)
        check(index.magic == b"RDFIDX05", "expected an original V5 source")
        full = index.count // BLOCK
        check(full > 0, "expected at least one complete frame")
        dest.write(struct.pack("<I", min(full, limit)))
        for i in positions(full, limit):
            rows = index.read(i)
            size = index.entry(i)[4]
            start = index.offsets[i]
            dest.write(struct.pack("<I", size))
            dest.write(index.data[start:start + size])
            dest.write(struct.pack(f"<{BLOCK * 3}Q", *(v for row in rows for v in row)))
        return index.identity


def build(work, baseline, arm):
    source = work / "v5_replay.rs"
    shutil.copyfile(HERE / source.name, source)
    executable = work / "probe"
    flags = []
    if arm == "before":
        shutil.copyfile(baseline, work / "block_codec.rs")
        flags.extend(["--cfg", "legacy"])
    else:
        shutil.copytree(CODEC, work / "block_codec")
    command = ["rustc", "--edition=2024", "-O", *flags, source.name, "-o", executable.name]
    subprocess.run(command, cwd=work, check=True)
    return executable


def timed(executable, sample):
    # Each probe emits eight short lines. wait4 reports this process only,
    # avoiding the peak over all prior compiler and benchmark children.
    with tempfile.TemporaryFile("w+t") as output:
        with subprocess.Popen([executable, sample], stdout=output) as child:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
            check(child.returncode == 0, "codec replay failed")
        output.seek(0)
        lines = list(csv.reader(output))
    check(len(lines) == 8, "missing timing round")
    peak = usage.ru_maxrss if sys.platform == "darwin" else 1024 * usage.ru_maxrss
    return peak, [[int(v) for v in row] for row in lines]


def run(args, scratch):
    probes = {}
    for arm in sorted(set(ARMS)):
        path = scratch / arm
        path.mkdir()
        probe = build(path, args.baseline, arm)
        source = args.baseline if arm == "before" else CODEC / "mod.rs"
        probes[arm] = probe, sha(probe), sha(source)
    samples = {}
    for order in ["spo", "osp", "pos", "pso"]:
        sample = scratch / order
        identity = extract(args.store / order, sample, args.frames)
        samples[order] = sample, identity, sha(sample)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["label", "sequence", "arm", "order", "binary_sha256", "module_sha256",
                     "header_directory_sha256", "sample_sha256", "peak_rss_bytes", "round", "frames", "frame_bytes",
                     "encoded_capacity_sum", "max_encoded_capacity", "decoded_capacity_bytes",
                     "encode_ns", "decode_ns"])
    reference = {}
    for position, arm in enumerate(ARMS):
        probe, binary, module = probes[arm]
        for order, (sample, identity, sample_hash) in samples.items():
            peak, measurements = timed(probe, sample)
            for index, row in enumerate(measurements):
                writer.writerow([args.label, position, arm, order, binary, module, identity, sample_hash,
                                 peak, *row])
                check(row[0] == index and len(row) == 8, "malformed timing row")
                check(reference.setdefault(order, row[1:3]) == row[1:3], "different encoded sizes")
            sys.stdout.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="original V5 block_codec.rs")
    parser.add_argument("store", type=Path)
    parser.add_argument("--label", required=True)
    parser.add_argument("--frames", type=int, default=1024)
    args = parser.parse_args()
    if not 1 <= args.frames <= 65536:
        parser.error("expected 1 to 65536 complete frames per permutation")
    with tempfile.TemporaryDirectory(prefix="tl-v5-") as scratch:
        run(args, Path(scratch))


if __name__ == "__main__":
    main()
