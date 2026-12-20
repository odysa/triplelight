#!/usr/bin/env python3
"""Bound packed-tail applicability from an RDFIDX05 footer without decoding any payload.

Each prefix of at least 512 rows must contain at least two end fences. The
true ID span contains the observed fence interval. A prefix covering m
fences has at most (m+1)*256-1 rows. These two inequalities only rule out
candidates. The query planner checks actual cardinalities, endpoint IDs,
cache availability, skew and compatible join structure.
"""
import argparse
from collections import Counter
import hashlib
from itertools import groupby
import json
from pathlib import Path
import struct

ENTRY = struct.Struct("<QQQIQ")


def profile(path):
    with path.open("rb") as source:
        header = source.read(24)
        version, rows, block_rows = struct.unpack("<8sQQ", header)
        if version != b"RDFIDX05" or block_rows != 256:
            raise ValueError("need a plain RDFIDX05 order")
        frames = (rows + 255) // 256
        source.seek(-32 - frames * ENTRY.size, 2)
        directory = source.read(frames * ENTRY.size)
        digest = hashlib.sha256(header)
        digest.update(directory)
        if digest.digest() != source.read(32):
            raise ValueError("directory identity mismatch")
    counts = {k: Counter() for k in ("two_fences", "possible_dense", "possible_sparse")}
    for _, group in groupby(ENTRY.iter_unpack(directory), lambda row: row[:2]):
        first = next(group)
        size = 1
        for end in group:
            size += 1
        if size < 2:
            continue
        upper_rows = (size + 1) * 256 - 1
        words = (end[2] >> 6) - (first[2] >> 6) + 1
        # Optimistic cap. Ignore per-entry bookkeeping, allocator overhead,
        # non-full boundaries and the slightly smaller real cache share.
        fits_words = words <= upper_rows // 2 and words * 8 + ((words + 63) // 64 + 1) * 4 <= 16 << 20
        fits_offsets = end[2] - first[2] < 2**32 and max(0, size - 2) * 256 + size * 16 <= 16 << 20
        for name, keep in [("two_fences", True), ("possible_dense", fits_words), ("possible_sparse", fits_offsets)]:
            if keep:
                counts[name]["prefixes"] += 1
                counts[name]["fences"] += size
    # Last-key tuple plus BlockMeta on the tested 64-bit builds.
    return dict(sha256=digest.hexdigest(), rows=rows, frames=frames,
                footer_directory_bytes=len(directory), open_directory_payload_bytes=frames * (24 + 16),
                upper_bounds=counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    args = parser.parse_args()
    print(json.dumps(profile(args.index), indent=2))
