"""Cross-check three simultaneous quantile constraints with seven groups of rank slots."""

from collections import Counter
from math import inf

from . import dispatch
from .role_costs import require


def rank(n, p):
    return 1 + (n*p-1)//100


def bounds(reference, observed, active):
    """Keep outside identities and allow all active times to change freely."""
    outside, target = sorted(reference), sorted(observed)
    width = len(target)
    free = width-len(outside)
    require(width and 0 <= free <= active and min(outside + target) >= 0, "bad clock cohort")
    groups = []
    low = start = 0
    for p in (50, 95, 99):
        stop = rank(width, p)
        if stop != start:
            value = target[stop-1]
            groups.extend(((stop-start-1, low, value), (1, value, value)))
            start, low = stop, value
    groups.append((width-start, low, max(outside+[low])))

    # Hall deficiency after grouping observations by their compatible slots.
    classes = Counter(sum(1 << i for i, (_, lo, hi) in enumerate(groups) if lo <= t <= hi)
                      for t in outside)
    changes = max(sum(n for mask, n in classes.items() if mask & subset == mask) -
                  sum(n for i, (n, _, _) in enumerate(groups) if (subset >> i) & 1)
                  for subset in range(1 << len(groups)))

    # Absolute error admits a sorted assignment. Choose how many outside
    # observations to assign to each group and charge its prefix differences.
    prices, done = {0: 0}, 0
    for width, lo, hi in groups:
        prefix = [0]
        for x in outside:
            prefix.append(prefix[-1] + max(lo-x, 0, x-hi))
        after = {}
        for old, cost in prices.items():
            least = max(old, done+width-free)
            for new in range(least, min(len(outside), old+width)+1):
                after[new] = min(after.get(new, inf), cost + prefix[new] - prefix[old])
        prices, done = after, done+width
    floor = ([0]*active + outside)[rank(len(outside)+active, 99)-1]
    return changes, prices[len(outside)], floor


def rows():
    _, active, _ = dispatch.observer()
    require(len(active) == 10, "changed observer")
    jobs = {tag: rows for tag, _, rows in dispatch.campaigns(dispatch.ARCHIVE, False)}
    for mode, label in (("ids", "IDs"), ("http", "HTTP")):
        base = jobs[f"full-crjmain-{mode}-base"]
        meeting = jobs[f"full-crj1-{mode}-meeting"]
        for attr, group in (("clock_ns", "Typed"), ("wall_ns", "All")):
            def cohort(rows):
                return {a.case: getattr(a, attr) for a in rows if getattr(a, attr) is not None}
            left, right = cohort(base), cohort(meeting)
            require(left.keys() == right.keys(), "different comparison sets")
            fixed = [t for k, t in left.items() if k not in active]
            require(len(fixed) == (1202 if group == "Typed" else 2648), "outside cases")
            a, b, c = bounds(fixed, right.values(), len(active))
            yield [label, group, f"{len(fixed):,}", str(a), f"{b:,}", f"{c/1e9:.3f}"]


if __name__ == "__main__":
    for row in rows():
        print("| " + " | ".join(row) + " |")
