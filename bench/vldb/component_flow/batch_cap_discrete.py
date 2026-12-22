"""Post-registration analysis by bounded stars-and-bars.

The k=1 coefficients are formal values only. That case lacks the
two postings required by the shifted construction.
"""

import gzip
import json
from collections import Counter, defaultdict
from fractions import Fraction
from math import comb

from .batch_cap_receipts import ROOT, TRACE
from .validate import prove


def compositions(total, parts, singles, d):
    """Coefficient of (x+...+x^d)^parts with exactly singles ones."""
    if not 0 <= singles <= parts or d < 2:
        raise ValueError("need a valid composition with cap at least two")
    other = parts - singles
    left = total - singles - 2 * other
    if other == 0:
        return int(left == 0)
    if left < 0:
        return 0
    count = sum(
        (-1) ** j * comb(other, j) * comb(left - j * (d - 1) + other - 1, other - 1)
        for j in range(min(other, left // (d - 1)) + 1)
    )
    return comb(parts, singles) * count


def counts(h, k, d, head):
    """Intersection width head followed by positive parts of total h−head."""
    result = Counter()
    for p in range(1, h - head + 1):
        for singles in range(p + 1):
            multiplicity = compositions(h - head, p, singles, d)
            if multiplicity:
                a = singles + (head == 1)
                price = Fraction((p + 1) * (k + 2) - a, k + p + 1)
                result[price] += multiplicity
    return result


def verify(h, k, d, chi, u, expected):
    histogram = counts(h, k, d, 2)
    target = Fraction(chi * (k + 2), k + chi)
    above = sum(num for price, num in histogram.items() if price > target)
    below = sum(num for price, num in histogram.items() if price < target)
    bins = [below, histogram[target], above]
    prove(expected == [bins, str(min(histogram))], "independent composition count mismatch")
    criterion = (u - 2) * k * k + (u - 3) * k >= (u - 1) * chi
    prove(criterion == (below == 0), "jump threshold mismatch")
    return bins


def derive(root=ROOT):
    phases = defaultdict(Counter)
    tight = Counter()
    extra = []
    gaps = defaultdict(list)
    matched = set()
    with gzip.open(root / TRACE, "rb") as fh:
        for line in fh:
            panel, key, record = json.loads(line)
            if panel != "widths":
                continue
            h, k, d = key
            prove(tuple(key) not in matched, "duplicate parameter cell")
            matched.add(tuple(key))
            chi, lo, up, observed = record
            lower, upper = Fraction(lo), Fraction(up)
            u = h - 1 - (chi - 2) * d
            if observed is not None:
                bins = verify(h, k, d, chi, u, observed)
                name = "formal" if k == 1 else "frozen" if k * k >= 2 * chi else "residual"
                stats = phases[name]
                stats["cells"] += 1
                stats["weaker_cells"] += bool(bins[0])
                stats.update(dict(zip(("below", "equal", "above"), bins)))
            if lower == upper:
                tight["separated"] += 1
                continue
            if observed is not None and k * k >= 2 * chi:
                tight["registered"] += 1
                continue
            initial = Fraction(h * (k + 1), h + k)
            prices = [min(counts(h, k, d, head)) for head in range(1, min(h, 3))]
            revised = max(lower, min(initial, max(prices)))
            prove(lower <= revised <= upper, "impossible supplemental lower")
            cell = f"{h}/{k}/{d}"
            if revised == upper:
                extra.append(cell)
                tight["supplemental"] += 1
            else:
                gaps[str(upper - revised)].append(cell)
                tight["open"] += 1
    prove(matched == {(h, k, d) for h in range(1, 17) for k in range(1, 17) for d in range(1, h + 1)},
          "incomplete width grid")
    return dict(
        schema=1,
        composition_counts=dict(phases),
        status=tight,
        cell_order="h/k/d",
        supplemental_cells=extra,
        open_bound_differences=gaps,
    )


if __name__ == "__main__":
    print(json.dumps(derive(), sort_keys=True, indent=2))
