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

The first five patterns use one predicate. The unique pattern orders both endpoints by
increasing ID. The ordered pattern repeats diagonal pairs. The late pattern
appends the first pair once more to invalidate all six orders. Partial and
random use the same distinct pairs in subject-major and scrambled order.
Subject-major order preserves SPO, SOP and PSO across object resets.

For exact verification, compare long predicate runs with more predicates
than fit the cursor budget. Build each snapshot once and keep it immutable.

    python3 bench/vldb/build_ordered.py runs.nt --pattern predicates --predicates 8604 --rows 4405248
    python3 bench/vldb/build_ordered.py sparse.nt --pattern sparse-predicates --predicates 8604 --rows 4405248
    python3 bench/vldb/build_ordered.py limit.nt --pattern predicates --predicates 24576 --rows 6291456
    python3 bench/vldb/build_ordered.py spill.nt --pattern predicates --predicates 24577 --rows 6291712

The grid visits each (subject, predicate) pair once and cycles through
65,521 objects using an affine map. The sparse variant relabels objects
to interleave them with predicate IRIs in dictionary order. Predicate
frequencies and object equality stay the same. The last two examples
straddle the compact cursor limit at 256 rows per predicate.
"""
import argparse
import math
from pathlib import Path

PREDICATE_PATTERNS = ("predicates", "sparse-predicates")


def generate(out, pattern, rows, predicates=None):
    if pattern in PREDICATE_PATTERNS:
        for i in range(rows):
            s, p = divmod(i, predicates)
            o = (s * 11939 + p * 131) % 65521
            if pattern == "sparse-predicates":
                out.write(b"<urn:s%04d> <urn:p%05d> <urn:p%05d-o%05d> .\n" % (s, p, o % predicates, o))
            else:
                out.write(b"<urn:s%04d> <urn:p%05d> <urn:o%05d> .\n" % (s, p, o))
        return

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
    parser.add_argument("--pattern", choices=("unique", "ordered", "partial", "random", "late", *PREDICATE_PATTERNS), default="unique")
    parser.add_argument("--predicates", type=int, help="distinct predicate count for a predicate grid")
    parser.add_argument("--rows", type=int, help="default 4,300,000 unique or 4,194,304 grid rows before the late append")
    args = parser.parse_args()
    if args.output.suffix != ".nt":
        parser.error("output must have a .nt extension")
    rows = args.rows if args.rows is not None else (4_300_000 if args.pattern == "unique" else 4_194_304)
    if rows < 1:
        parser.error("--rows must be positive")
    if args.pattern in PREDICATE_PATTERNS:
        if args.predicates is None or not 1 <= args.predicates <= rows:
            parser.error("predicate grids require --predicates between 1 and the row count")
    elif args.predicates is not None:
        parser.error("--predicates requires a predicate grid")
    with args.output.open("xb") as out:
        generate(out, args.pattern, rows, args.predicates)


if __name__ == "__main__":
    main()
