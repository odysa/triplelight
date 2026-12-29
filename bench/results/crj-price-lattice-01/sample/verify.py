"""Validate archived inputs, all rational summaries and publication checksums offline."""

import argparse
import csv
import io
import json
from pathlib import Path
import sys

if not __debug__:
    raise RuntimeError("Run with assertions enabled")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from analyze import tables
from archive import HERE, encode, extract, pinned, require, validate


LAWS = "6282054059b0ccf8b6113ee684d05b555d08984fdf3598fa8501c499aaf86ef1"


def check_files():
    seen = set()
    for line in (HERE / "SHA256SUMS").read_text("ascii").splitlines():
        h, name = line.split("  ")
        require(Path(name).name == name and name not in seen, "inventory")
        require(not (HERE / name).is_symlink(), "linked file")
        seen.add(name)
        pinned(HERE / name, h)
    require(seen | {"SHA256SUMS"} == {f.name for f in HERE.iterdir()}, "unlisted file")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, help="original all-cap game evidence.jsonl")
    parser.add_argument("--slots", type=Path, help="original lattice slots.json")
    args = parser.parse_args()
    if (args.evidence is None) != (args.slots is None):
        parser.error("supply both --evidence and --slots, or neither")
    check_files()
    raw = pinned(HERE / "laws.json", LAWS)
    rows = json.loads(raw)
    if args.evidence is not None:
        require(encode(extract(args.evidence, args.slots)) == raw, "different archived supports")
    for g in rows:
        validate(g)
    rendered = tables(rows)
    for name, data in rendered.items():
        require((HERE / name).read_bytes() == data, name)
    entries = list(csv.DictReader(io.StringIO(rendered["budgets.tsv"].decode("ascii")), delimiter="\t"))
    for rule in ("mod", "floor"):
        require(all(r[rule+"_excess_low"] == r[rule+"_excess_high"] for r in entries), "open gap")
        require(sum(r[rule+"_excess_low"] != "0" for r in entries) == 88, "bias census")
    print(f"{len(rows)} lotteries, {sum(len(g['support']) for g in rows)} intervals, "
          f"{len(entries)} budget rows. External archives checked = {args.evidence is not None}")


if __name__ == "__main__":
    main()
