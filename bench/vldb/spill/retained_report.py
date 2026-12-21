"""Check exact compressed-index admissions, refusals, ordered answers and cleanup."""
import argparse
import csv
import io
import json
from pathlib import Path

from .packed import ROOT
from .retained import HEADER, LAYOUTS, forecast

COLUMNS = (*HEADER, "correct", "valid", "clean")


def extract(text):
    rows = [line.split("retained-check ", 1)[1].split()
            for line in text.splitlines() if "retained-check " in line]
    if not rows or any(len(r) != len(COLUMNS) for r in rows):
        raise ValueError("malformed or absent retained-index records")
    return "\n".join("\t".join(row) for row in [COLUMNS, *rows])


def check(text):
    expected = {tuple(map(str, r[:4])): tuple(map(str, r[4:])) for r in forecast()}
    source = csv.reader(io.StringIO(text), delimiter="\t")
    if tuple(next(source, ())) != COLUMNS:
        raise ValueError("unexpected columns")
    totals = {name: dict(ok=0, input=0, table=0, reader=0, growth=0, overlap=0,
                         selected=0, fallback=0, retained=0, spill=0, aborted=0)
              for name in LAYOUTS}
    for row in source:
        key = tuple(row[:4])
        if key not in expected or len(row) != len(COLUMNS):
            raise ValueError(f"unexpected, repeated or malformed record {key}")
        if tuple(row[4:-3]) != expected.pop(key) or row[-3:] != ["1"]*3:
            raise ValueError(f"answer, gate, accounting or cleanup mismatch {key}")
        _, layout, _, _ = key
        data = dict(zip(HEADER[5:], map(int, row[5:-3]), strict=True))
        if row[4] == "ok":
            stage = "ok"
        elif not data["spill"]:
            stage = "input"
        elif data["unwound"] == 40:
            stage = "table"
        elif data["refused"] == 4096+32+2*48:
            stage = "reader"
        elif data["refused"] == 2*48:
            stage = "overlap"
        elif data["refused"] in (48, 72):
            stage = "growth"
        else:
            raise ValueError(f"unknown refusal stage {key}")
        stats = totals[layout]
        stats[stage] += 1
        for field in ("selected", "fallback", "retained", "spill", "aborted"):
            stats[field] += data[field]
    if expected:
        raise ValueError(f"missing {len(expected)} records")
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", type=Path)
    args = parser.parse_args()
    if args.extract:
        print(extract(args.extract.read_text()))
    else:
        print(json.dumps(check((ROOT / "retained.tsv").read_text()), indent=2, sort_keys=True))
