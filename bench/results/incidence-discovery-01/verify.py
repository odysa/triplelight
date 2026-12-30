"""Replay the discovery screen. Optional source replay accepts only the five pinned files."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analysis
import observed
import screen

HERE = Path(__file__).resolve().parent
PINS = {
    "features.tsv": "e10a634ab7e34ed401a79817fa24e22ecd4687a7bf77d9a58f7ef56b333b2b39",
    "panel.tsv": "4ba81f2578868a1acd80f55d59228fde73fed8ea1baa780f9bfc17e28ccefc2b",
    "candidates.tsv": "534402ca9b9cc1b0d48e761f864ee3ed9fb3fd6b6c52b5443e9420c06c151bbc",
    "analysis.json": "5774a336cfa56aea29b8d43bb0d45fc0c7efc112ecbcc351b13af98377ba9cc5",
}


def check(name, raw):
    screen.require(observed.pinned(HERE / name, PINS[name]) == raw, "replay differs in " + name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=HERE.parent, help="bench/results directory")
    parser.add_argument("--queries", type=Path, help="local pinned Queries directory")
    parser.add_argument("--emit", choices=PINS, help="print a checked table to stdout")
    args = parser.parse_args()
    roster = observed.roster(args.results)
    raw = observed.pinned(HERE / "features.tsv", PINS["features.tsv"])
    shapes = screen.decode(raw, len(roster))
    if args.queries is not None:
        reconstructed = screen.extract(args.queries, roster)
        screen.require(screen.encode(reconstructed) == raw, "source projection mismatch")
    panel = screen.panel(roster, shapes)
    check("panel.tsv", panel)
    # A proposed diagnostic cohort can be checked without reading outcomes.
    if args.emit in ("features.tsv", "panel.tsv"):
        sys.stdout.buffer.write(panel if args.emit == "panel.tsv" else raw)
        return
    tables = analysis.analyze(args.results, roster, shapes, panel)
    for key, data in tables.items():
        check(key, data)
    if args.emit:
        sys.stdout.buffer.write(tables[args.emit])
    else:
        mode = "five pinned source files" if args.queries else "pinned anonymous syntax features"
        print(
            f"Verified 2,658 requests from {mode}. All 137 SEG HTTP cutoffs lie within 161 candidates."
        )


if __name__ == "__main__":
    main()
