"""Exact checks for current-only and future-aware spill reservations."""
import argparse
import csv
import io
import json
from pathlib import Path

from .certified import BASE, BOUNDARIES, DEMANDS, HEADER, MAIN, MATCHED, MODES, forecast
from .certified_oracle import grid
from .packed import ROOT
from .staged import staged_peak
from .staged_report import check as check_previous


def extract(text):
    marker = "certified-check "
    rows = [line.split(marker, 1)[1].split() for line in text.splitlines() if marker in line]
    count = len(MAIN)*len(DEMANDS)+len(MODES)*(len(BOUNDARIES)+len(MATCHED))
    if len(rows) != count or any(len(r) != len(HEADER)+1 for r in rows):
        raise ValueError("missing or malformed capture")
    return "\n".join("\t".join(row) for row in [(*HEADER, "valid"), *rows])


def previous(text):
    check_previous(text)
    return [r for r in list(csv.reader(io.StringIO(text), delimiter="\t"))[1:] if r[2] == BASE]


def check(text, prior):
    source = csv.reader(io.StringIO(text), delimiter="\t")
    if tuple(next(source, ())) != (*HEADER, "valid"):
        raise ValueError("wrong columns")
    cells, controls = {}, []
    for row in forecast():
        got = next(source, [])
        if got != [*map(str, row), "1"]:
            raise ValueError(f"unexpected or missing receipt {row[:5]}")
        cells.setdefault(row[:4], {})[row[4]] = dict(zip(HEADER, row, strict=True))
        if row[4] == BASE and len(controls) < len(DEMANDS):
            controls.append(got[2:])
    if next(source, None) is not None or controls != previous(prior):
        raise ValueError("unexpected record or different staged control")
    return cells


def summarize(cells, modes):
    successes = {m: {key for key, row in cells.items() if row[m]["status"] == "ok"} for m in modes}
    changes = {}
    for m in modes[1:]:
        deltas = {key: cells[key][m]["peak"]-cells[key][BASE]["peak"]
                  for key in successes[m] & successes[BASE]}
        changes[m] = dict(gained=sorted(successes[m]-successes[BASE]),
                          lost=sorted(successes[BASE]-successes[m]),
                          same_successes=len(deltas),
                          larger_peak=sum(v > 0 for v in deltas.values()),
                          smaller_peak=sum(v < 0 for v in deltas.values()),
                          max_extra=max(deltas.values(), default=0))
    return dict(cases=len(cells), completions={m: len(s) for m, s in successes.items()},
                all_failed=sorted(set(cells).difference(*successes.values())), changes=changes)


def matched(cells):
    # A planner observing only counts, prefix records and total run bytes
    # cannot know which of these two continuations it must serve.
    a = cells["wide", 256, 513, 2]
    b = cells["shifted", 256, 513, 16]
    if {r["spill"] for case in (a, b) for r in case.values()} != {18192}:
        raise ValueError("aggregate run lengths differ")
    if a["eager"]["rows"] != 515 or b["terminal"]["rows"] != 529:
        raise ValueError("expected individual witnesses")
    old = range(513, 38_086//72+1)
    good_a = [n for n in old if n >= 515 or staged_peak(n, 515) <= 47_537]
    good_b = [n for n in old if n >= 529 or staged_peak(n, 529) <= 50_065]
    if not good_a or not good_b or set(good_a) & set(good_b):
        raise ValueError("a single capacity covers both suffixes")
    return dict(wide=good_a, shifted=good_b, bytes=18192)


def results():
    cells = check((ROOT / "certified.tsv").read_text(), (ROOT / "staged.tsv").read_text())
    main = {("wide", 412, e, l): cells["wide", 412, e, l] for e, l in DEMANDS}
    extra = {k: r for k, r in cells.items() if k not in main}
    return dict(attempts=sum(len(row) for row in cells.values()), prior=summarize(main, MAIN),
                boundaries=summarize(extra, MODES), matched=matched(cells), grid=grid())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", type=Path)
    args = parser.parse_args()
    print(extract(args.extract.read_text()) if args.extract else json.dumps(results(), indent=2, sort_keys=True))
