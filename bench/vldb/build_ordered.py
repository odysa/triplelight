#!/usr/bin/env python3
r"""Generate deterministic N-Triples order controls for the storage benchmark.

From the checkout root, set A and B to the release binaries and run

    for p in unique ordered partial random late; do
        python3 bench/vldb/build_ordered.py "$p.nt" --pattern "$p"
        python3 bench/vldb/storage.py "$A" "$B" "$p.nt" "$p.json" \
            --six-orders --low-memory 65 --sample-space-ms 100
    done

Each JSON report compares four and six default-budget orders, plus four
orders at 65 MiB. For 100M triples use --pattern partial --rows 100000000
or another grid pattern. Unique pairs use 2 * rows + 1 dictionary terms.
To cross the former 100M-term ceiling, use --pattern unique --rows 50000000
with a current external builder. Older binaries reject this input.

The predicate is constant. The unique pattern orders both endpoints by
increasing ID. The ordered pattern repeats diagonal pairs. The late pattern
appends the first pair once more to invalidate all six orders. Partial and
random use the same distinct pairs in subject-major and scrambled order.
Subject-major order preserves SPO, SOP and PSO across object resets.
"""
import argparse
import math
from pathlib import Path


def generate(out, pattern, rows):
    if pattern == "unique":
        digits = max(8, len(str(rows - 1)))
        for i in range(rows):
            value = str(i).zfill(digits)
            out.write(f"<urn:s{value}> <urn:p> <urn:o{value}> .\n".encode("ascii"))
        return

    width = 1 + math.isqrt(rows - 1)
    digits = max(4, len(str(width - 1)))
    subjects = [f"<urn:s{i:0{digits}d}> <urn:p> ".encode("ascii") for i in range(width)]
    objects = [f"<urn:o{i:0{digits}d}> .\n".encode("ascii") for i in range(width)]
    # An affine permutation visits each pair exactly once without a row array.
    stride = 1_000_003
    while math.gcd(stride, rows) != 1:
        stride += 2
    for i in range(rows):
        position = (stride * i + 12_345) % rows if pattern == "random" else i
        s, o = divmod(position, width)
        out.write(subjects[s] + objects[s if pattern in ("ordered", "late") else o])
    if pattern == "late":
        out.write(subjects[0] + objects[0])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("output", type=Path, help="new .nt file")
    parser.add_argument("--pattern", choices=("unique", "ordered", "partial", "random", "late"), default="unique")
    parser.add_argument("--rows", type=int, help="default 4,300,000 unique or 4,194,304 grid rows before the late append")
    args = parser.parse_args()
    if args.output.suffix != ".nt":
        parser.error("output must have a .nt extension")
    rows = args.rows if args.rows is not None else (4_300_000 if args.pattern == "unique" else 4_194_304)
    if rows < 1:
        parser.error("--rows must be positive")
    with args.output.open("xb") as out:
        generate(out, args.pattern, rows)


if __name__ == "__main__":
    main()
