"""Check output transitions, all staged spill receipts and allocator sensitivity."""
import argparse
import csv
import io
import json
from itertools import product
from pathlib import Path

from .packed import ROOT
from .staged import DEMANDS, HEADER, MODES, forecast, staged_peak

CAPACITY = ("checked", "success", "refusals", "wider_vectors", "max_excess_bytes")


def extract(text, capacities=False):
    header, marker = (CAPACITY, "stage-capacities ") if capacities else ((*HEADER, "valid"), "stage-check ")
    rows = [line.split(marker, 1)[1].split() for line in text.splitlines() if marker in line]
    if len(rows) != (1 if capacities else len(DEMANDS)*len(MODES)) or any(len(r) != len(header) for r in rows):
        raise ValueError("missing or malformed capture")
    return "\n".join("\t".join(row) for row in [header, *rows])


def check(text):
    source = csv.reader(io.StringIO(text), delimiter="\t")
    if tuple(next(source, ())) != (*HEADER, "valid"):
        raise ValueError("wrong columns")
    answered = {mode: set() for mode in MODES}
    for row in forecast():
        if tuple(next(source, ())) != (*map(str, row), "1"):
            raise ValueError(f"unexpected or missing receipt {row[:3]}")
        if row[3] == "ok":
            answered[row[2]].add(row[:2])
    if next(source, None) is not None:
        raise ValueError("unexpected extra record")
    return answered


def capacity_counts(text):
    rows = list(csv.reader(io.StringIO(text), delimiter="\t"))
    if len(rows) != 2 or tuple(rows[0]) != CAPACITY:
        raise ValueError("wrong capacity capture")
    counted = dict(zip(CAPACITY, map(int, rows[1]), strict=True))
    total, passed, failures, wider, excess = counted.values()
    # For each old size and width just one refusal, one byte below the
    # cost of adding a single slot. All larger boundaries permit a step.
    if total != 2*5*(1+sum(range(1, 33))) or failures != 5*33 or passed+failures != total:
        raise ValueError("missing capacity boundary")
    if not (0 <= wider <= passed and excess >= 0 and bool(wider) == bool(excess)):
        raise ValueError("inconsistent vector capacities")
    return counted


def envelope(size, quantum, overhead):
    if not size:
        return 0
    if quantum is None:
        return (1 << (size-1).bit_length()) + overhead
    return ((size+quantum-1)//quantum)*quantum + overhead


def order_peak(n, j, ids, first, second, quantum=1, overhead=0):
    """Apply the hypothetical rounding independently per allocation."""
    def cost(request):
        return envelope(request, quantum, overhead)

    old = n*cost(ids)+cost(first*n)+cost(second*n)
    move1 = old+cost(first*j)
    move2 = n*cost(ids)+cost(second*n)+cost(first*j)+cost(second*j)
    full = j*cost(ids)+cost(first*j)+cost(second*j)
    together = full+cost(first*n)+cost(second*n)
    return max(move1, move2, full), together


def rounding():
    grid = [(q, 0) for q in (1, 8, 16, 32, 64, 256, 4096, None)] + [(16, 16)]
    checked = 0
    for n, d, large, small, (q, h) in product(
            range(17), (8, 24, 56, 96), (16, 24, 32), (8, 16), grid):
        for j in range(n+1, n+max(1, n)+1):
            chosen, old = order_peak(n, j, d, large, small, q, h)
            reverse, _ = order_peak(n, j, d, small, large, q, h)
            model, _ = order_peak(n, j, d, large, small)
            if not model <= chosen <= reverse <= old:
                raise ValueError("move order or simultaneous bound")
            if q and chosen > model+(j+2)*(q-1+h):
                raise ValueError("rounding envelope")
            checked += 1
    examples = []
    for n, j in ((256, 257), (256, 358), (257, 358), (257, 514), (514, 515)):
        for q, h in grid:
            staged, together = order_peak(n, j, 24, 24, 24, q, h)
            exact = staged_peak(n, j)
            examples.append(dict(n=n, j=j, quantum=q or "next_power_of_two", overhead=h,
                                 staged=staged, together=together,
                                 upper=exact+(j+2)*(q-1+h) if q else None))
    return dict(checked=checked, examples=examples)


def suffix_choices():
    """At a fixed full prefix, enumerate every first capacity fitting the old charge."""
    possible = [j for j in range(257, 513) if 72*j+48*256 <= 38_086]
    late = [j for j in possible if 72*359+48*j <= 39_249]
    early = [j for j in possible if j >= 358 or 72*358+48*j <= 38_086]
    if set(early) & set(late):
        raise ValueError("a common old transition survives")
    # The same smaller first step now suffices for either suffix.
    if not (staged_peak(256, 257) <= 30_792 and staged_peak(257, 358) <= 30_792
            and staged_peak(257, 359) <= 39_249):
        raise ValueError("staged transition cannot serve both")
    return dict(old_choices=possible, old_late=late, old_early=early, staged_witness=257)


def results():
    successes = check((ROOT / "staged.tsv").read_text())
    comparisons = {}
    for a, b in (("flat", "staged_flat"), ("packed", "staged_packed_open"),
                 ("guarded", "staged_packed"), ("staged_flat_open", "staged_flat"),
                 ("staged_packed_open", "staged_packed"), ("staged_flat", "staged_packed")):
        comparisons[f"{a}_to_{b}"] = dict(gained=sorted(successes[b]-successes[a]),
                                           lost=sorted(successes[a]-successes[b]))
    return dict(attempts=len(DEMANDS)*len(MODES),
                completions={m: len(rows) for m, rows in successes.items()},
                failures_in_all=sorted(set(DEMANDS).difference(*successes.values())),
                changes=comparisons, suffix=suffix_choices(), rounding=rounding(),
                capacities=capacity_counts((ROOT / "staged-capacities.tsv").read_text()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--extract", type=Path)
    choice.add_argument("--capacities", type=Path)
    args = parser.parse_args()
    if capture := args.extract or args.capacities:
        print(extract(capture.read_text(), args.capacities is not None))
    else:
        print(json.dumps(results(), indent=2, sort_keys=True))
