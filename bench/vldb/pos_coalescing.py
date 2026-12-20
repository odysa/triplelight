#!/usr/bin/env python3
"""Replay the same sliced POS store under rotated read coalescing thresholds."""

import argparse
from collections import Counter
from contextlib import ExitStack
import csv
import hashlib
import os
from pathlib import Path
import subprocess
import sys

if __package__:
    from .verify_frames import Index, PIECE, check
else:
    from verify_frames import Index, PIECE, check


def extent(piece):
    offset, _, _, last, flag, skip, _ = piece
    bits = flag - 65 if 65 <= flag <= 127 else flag & 127
    length = ((skip + last + 1) * bits + 7) // 8 - skip * bits // 8
    return offset, length


def gaps(path):
    counts = Counter()
    with ExitStack() as stack:
        index = Index(path, stack)
        check(index.sliced and not index.capped, f"{path} must use RDFPOS07 or RDFPOS08")
        for frame in range(index.blocks):
            start = index.offsets[frame]
            if (index.entry(frame)[4] & 0xFFFFFFFF) < 51:
                continue
            data = index.data
            if data[start + 24] != 253 or data[start + 26] != 2:
                continue
            left, n = extent(PIECE.unpack_from(data, start))
            right, m = extent(PIECE.unpack_from(data, start + 27))
            if n > 0 and m > 0:
                check(right >= left + n and right + m <= left + 12_342, "invalid source pair")
                counts[right - left - n] += 1
    return counts


def schedule(limits):
    for block in range(len(limits)):
        rotated = limits[block:] + limits[:block]
        for sequence, limit in enumerate(rotated + rotated[::-1]):
            yield block, sequence, limit


def run(args):
    hist = gaps(args.store / "pos")
    with args.probe.open("rb") as binary:
        digest = hashlib.file_digest(binary, "sha256").hexdigest()
    reference = None
    expected = None
    writer = csv.writer(sys.stdout, lineterminator="\n")
    header = False
    for block, sequence, limit in schedule(args.limits):
        process = subprocess.run(
            [args.probe, *([args.store] * args.reopens)],
            env={**os.environ, "TRIPLELIGHT_TRACE_BLOCK_CACHE": "1", "TL_POS_COALESCE_BYTES": str(limit)},
            stdout=subprocess.PIPE, text=True, check=True,
        )
        rows = list(csv.DictReader(process.stdout.splitlines()))
        check(len(rows) == 2 * args.reopens, "wrong number of scans")
        if not header:
            writer.writerow(["label", "probe_sha256", "block", "sequence", "limit", *rows[0]])
            header = True
        saved = sum(freq for gap, freq in hist.items() if limit and gap <= limit)
        extra = sum(freq * gap for gap, freq in hist.items() if limit and gap <= limit)
        for i, row in enumerate(rows):
            writer.writerow([args.label, digest, block, sequence, limit, *row.values()])
            check((int(row["store"]), int(row["pass"])) == divmod(i, 2), "unexpected scan order")
            expected = expected or row["sha256"]
            check(row["sha256"] == expected, "ordered POS digest drift")
            if i % 2 == 0:
                counters = (int(row["pos_reads"]), int(row["pos_bytes"]),
                            int(row["osp_reads"]) + saved, int(row["osp_bytes"]) - extra)
                reference = reference or counters
                check(reference == counters, "unexpected source requests")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("--label", required=True)
    parser.add_argument("--limits", type=int, nargs="+", default=[0, 32, 64, 128, 512, 1024])
    parser.add_argument("--reopens", type=int, default=4)
    args = parser.parse_args()
    if args.reopens <= 0 or args.limits[0] != 0 or any(v < 0 or v > 65535 for v in args.limits):
        parser.error("use positive reopens and unsigned 16-bit limits beginning at zero")
    run(args)


if __name__ == "__main__":
    main()
