"""Replay ordinal, answer and cleanup checks for every packed spill control."""
import argparse
import csv
import io
import json
from pathlib import Path

from .packed import COLUMNS, ROOT, forecast
from .verify import prediction

EXTRA = ("peak", "aborted", "refusals", "materialized", "correct", "clean", "valid")
HEADER = COLUMNS + EXTRA


def extract(text):
    """Preserve every attempted cell, including a failing final assertion."""
    rows = [s.split("record-check ", 1)[1].split()
            for s in text.splitlines() if "record-check " in s]
    if not rows or any(len(r) != len(HEADER) for r in rows):
        raise ValueError("no parseable record checks or malformed attempt")
    return "\n".join("\t".join(row) for row in [HEADER, *rows])


def workspace(case, stream, limit):
    """Pinned 64-bit layout for the same host as the direct-order controls."""
    if case in ("left", "right", "dense"):
        model = prediction(case, stream == "1", int(limit), "direct")
        return model[1], model[-1]
    rows = 2053
    if case == "group":
        # One complete partition of four slots, row header and ordinal.
        return max(2*65536, rows*(4*8+24+8)), rows+3
    # Four simultaneous buffers, two sort keys at 72 bytes per cell.
    return 4*65536 + ((rows+3)//4)*2*72, 3*rows


def check(text):
    expected = {tuple(map(str, row[:5])): row[5:] for row in forecast()}
    source = csv.reader(io.StringIO(text), delimiter="\t")
    if tuple(next(source, ())) != HEADER:
        raise ValueError("wrong columns")
    summary = {}
    for row in source:
        key = tuple(row[:5])
        if len(row) != len(HEADER) or key not in expected:
            raise ValueError(f"malformed, unexpected or repeated record {key}")
        case, codec, stream, ids, limit = key
        status = row[5]
        rows, spill, peak, aborted, refusals, materialized, correct, clean, valid = map(int, row[6:])
        if expected.pop(key) != (status, rows, spill):
            raise ValueError(f"status, rows or spill diverged for {key}")
        refused = int(status == "limit")
        if ((correct, clean, valid) != (1, 1, 1) or (aborted, refusals) != (spill*refused, refused)
                or not 0 < peak <= int(limit) or materialized < rows):
            raise ValueError(f"answer or ledger invariant failed for {key}")
        if (peak, materialized) != workspace(case, stream, limit):
            raise ValueError(f"workspace or rows diverged from the operator ledger for {key}")
        totals = summary.setdefault(codec, dict(ok=0, limit=0, spill=0, aborted=0, per_case={}))
        totals[status] += 1
        totals["spill"] += spill
        totals["aborted"] += aborted
        if totals["per_case"].setdefault(case, spill) != spill:
            raise ValueError(f"unexpected spill size variation for {key}")
    if expected:
        raise ValueError(f"missing attempts {sorted(expected)}")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", type=Path)
    args = parser.parse_args()
    if args.extract:
        print(extract(args.extract.read_text()))
    else:
        print(json.dumps(check((ROOT / "packed.tsv").read_text()), indent=2, sort_keys=True))
