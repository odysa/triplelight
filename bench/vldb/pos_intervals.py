#!/usr/bin/env python3
"""Measure opportunities for predicate-filtered projection in unprojected stores."""

import argparse
from bisect import bisect_left
from collections import Counter
from contextlib import ExitStack
import json
from pathlib import Path

if __package__:
    from .verify_frames import Index, check, windows
else:
    from verify_frames import Index, check, windows


def classify(rows, osp):
    """Check exact projected rows for each admitted one- or two-frame interval."""
    p = rows[0][0]
    if p != rows[-1][0]:
        return "mixed", 0, 0

    def osp_key(row):
        return row[1], row[2], row[0]

    def locate(key):
        i = bisect_left(range(osp.blocks), key, key=lambda block: osp.entry(block)[:3])
        check(i < osp.blocks, "POS key beyond OSP")
        return i

    start, end = osp_key(rows[0]), osp_key(rows[-1])
    left, right = locate(start), locate(end)
    if right > left + 1:
        return "wide", 0, 0
    source = []
    size = 0
    for block in range(left, right + 1):
        source.extend(osp.read(block))
        size += osp.entry(block)[4]
    low, high = bisect_left(source, start), bisect_left(source, end)
    check(high < len(source) and source[low] == start and source[high] == end, "missing OSP endpoint")
    selected = [(tag, o, s) for o, s, tag in source[low:high + 1] if tag == p]
    check(rows == selected, "filtered OSP projection differs from POS")
    return ("contiguous" if high - low + 1 == len(rows) else "interrupted"), size, right - left + 1


def census(directory, samples, seed):
    with ExitStack() as stack:
        pos = Index(directory / "pos", stack)
        osp = Index(directory / "osp", stack)
        check(not pos.projected and pos.adaptive == osp.adaptive, "need matching unprojected indexes")
        check(pos.count == osp.count, "order counts differ")
        counts = {}
        for window in windows(pos.blocks, None, samples, 1, seed):
            i = window.start
            category, source, frames = classify(pos.read(i), osp)
            size = pos.entry(i)[4]
            projected = {"contiguous": 22, "interrupted": 24}.get(category, size)
            counts.setdefault(category, Counter()).update(
                blocks=1, original_bytes=size, source_bytes=source, source_frames=frames,
                projected_bytes=projected, saved_bytes=size - projected)
        return dict(seed=seed, samples=samples, triples=pos.count, pos_identity=pos.identity,
                    osp_identity=osp.identity, categories=counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path)
    parser.add_argument("--samples", type=int, default=1024)
    parser.add_argument("--seed", type=int, default=44)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("sample count must be positive")
    print(json.dumps(census(args.store, args.samples, args.seed), indent=2))


if __name__ == "__main__":
    main()
