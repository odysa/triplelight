"""Exact growth comparisons and complete receipts for guarded packed spill probes."""
import argparse
from collections import Counter
import csv
import io
import json
from pathlib import Path

from .guarded import HEADER, MODES
from .guarded_plan import complete
from .packed import ROOT


def advance(capacity, target, room, cost, header, guard=0):
    """Enumerate allowed replacement sizes directly, including overlap."""
    if room < capacity*cost:
        return None
    while capacity < target:
        old = capacity*header
        choices = [j for j in range(capacity+1, capacity+max(1, capacity)+1)
                   if j*cost+old <= room]
        if not choices:
            return None
        protected = [j for j in choices if j*cost+old <= room-guard]
        capacity = max(protected or choices)
    return capacity


def grid():
    # The common scale cancels. (3,2) corresponds to 72-byte slots
    # with 48-byte headers. Other ratios vary the mapping width.
    totals = Counter()
    for cost, header in ((2, 1), (3, 2), (7, 6)):
        for start in range(9):
            for target in range(start, start+10):
                for room in range(start*cost, start*cost+10*(cost+header)+1):
                    flat = advance(start, target, room, cost, header)
                    for saving in range(2*(cost+header)+1):
                        totals["cases"] += 1
                        loose = advance(start, target, room+saving, cost, header)
                        safe = advance(start, target, room+saving, cost, header, saving)
                        if flat is not None:
                            totals["flat_completes"] += 1
                            if safe != flat or loose is None or loose < flat:
                                raise ValueError((cost, header, start, target, room, saving))
                            if loose > flat:
                                # Even a pair producing no new rows needs
                                # enough room to hold the previous slots.
                                future = flat*cost
                                if advance(loose, target, future, cost, header) is not None:
                                    raise ValueError("larger prefix survived its separating continuation")
                                totals["larger_unguarded_capacity"] += 1
                        if flat is None and safe is not None:
                            totals["guarded_extra_completions"] += 1
                        if loose is not None and safe is None:
                            totals["guarded_lost_to_unguarded"] += 1
    return dict(totals)


def extract(text):
    rows = [line.split("growth-check ", 1)[1].split()
            for line in text.splitlines() if "growth-check " in line]
    if not rows or any(len(r) != len(HEADER)+1 for r in rows):
        raise ValueError("malformed growth capture")
    return "\n".join("\t".join(row) for row in [(*HEADER, "valid"), *rows])


def check(text, before):
    source = csv.reader(io.StringIO(text), delimiter="\t")
    if tuple(next(source, ())) != (*HEADER, "valid"):
        raise ValueError("wrong columns")
    observed = {}
    for row in complete():
        if before and row[2] == "guarded":
            continue
        got = tuple(next(source, ()))
        if got != (*map(str, row), "1"):
            raise ValueError(f"unexpected or missing receipt {row[:3]}")
        observed[row[:3]] = row[3]
    if next(source, None) is not None:
        raise ValueError("unexpected extra record")
    return observed


def results():
    before = check((ROOT / "guarded-before.tsv").read_text(), True)
    after = check((ROOT / "guarded.tsv").read_text(), False)
    if any(after[key] != outcome for key, outcome in before.items()):
        raise ValueError("the checked controls changed")
    counts = {m: dict(Counter(outcome for key, outcome in after.items() if key[2] == m))
              for m in MODES}
    changes = {}
    for m in MODES[1:]:
        lost, gained = [], []
        for (order, hits, plan), flat in after.items():
            if plan == "flat" and after[order, hits, m] != flat:
                (lost if flat == "ok" else gained).append([order, hits])
        changes[m] = dict(gained=gained, lost=lost)
    return dict(before=len(before), final=len(after), counts=counts, changes=changes, grid=grid())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", type=Path)
    args = parser.parse_args()
    print(extract(args.extract.read_text()) if args.extract else json.dumps(results(), indent=2, sort_keys=True))
