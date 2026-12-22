"""Sharp projection floors for one to three dependent OPTIONALs from marginal probes alone."""

from collections import Counter
from math import prod

from . import model
from audit_pack import require
from factor_diagnostic import encoded
from prepare import digest


def balance(base, missing, penalties):
    """Return the minimizing integer multiset, indexed by the missing mask."""
    model.counts([base, *missing, *penalties])
    width = len(missing)
    require(1 <= width <= 3 and len(penalties) == width, "unsupported width")
    require(all(a <= base for a in missing) and all(u >= 1 for u in penalties), "invalid projection")
    marginal = list(missing) + [0] * (3 - width)
    excess = [u - 1 for u in penalties] + [0] * (3 - width)
    total = sum(marginal)
    cells = [0] * 8
    if total <= base:
        cells[0] = base - total
        for i, n in enumerate(marginal):
            cells[1 << i] = n
    elif total >= 2 * base:
        cells[7] = total - 2 * base
        for i, n in enumerate(marginal):
            cells[7 ^ (1 << i)] = base - n
    else:
        pairs = total - base
        # Double misses in the complementary pair leave i available.
        bins = [max(0, pairs - n) for n in marginal]
        cost = [prod(excess[j] for j in range(3) if j != i) for i in range(3)]
        bins[cost.index(min(cost))] += pairs - sum(bins)
        for i, value in enumerate(bins):
            cells[7 ^ (1 << i)] = value
            cells[1 << i] = marginal[i] - pairs + value
    model.counts(cells)
    require(sum(cells) == base and not any(cells[1 << width:]), "invalid mass")
    require(all(sum(c for mask, c in enumerate(cells) if mask & (1 << i)) == n
                for i, n in enumerate(marginal)), "changed marginal")
    return cells[:1 << width]


def price(cells, penalties):
    return sum(c * prod(u for i, u in enumerate(penalties) if mask & (1 << i))
               for mask, c in enumerate(cells))


def stages(values, tails):
    complete = model.interval(values, tails)
    base = values[0]
    marginal = [base - values[1 << i] for i in range(len(tails))]
    penalties = [max(1, t[0]) for t in tails]
    constant = prod(max(1, t[-1]) for t in tails if t[0] == 0)
    cells = balance(base, marginal, penalties)
    result = dict(local=base, totals=base * constant,
                  singles=constant * price(cells, penalties), masks=complete["lower"])
    require(list(result.values()) == sorted(result.values()), "stronger information reduced the floor")
    return result


def assess(probes, values, widths):
    """Compare logical information sets independently of the cost of one shared scan."""
    totals = Counter()
    rows = {}
    for job in probes.entries:
        tails = [[values[i] for i in group] for group in job.tails]
        estimates = stages([values[i] for i in job.masks], tails)
        rows[job.key] = estimates
        totals["originals"] += 1
        totals["local"] += 1
        totals["singles"] += 1 + len(tails)
        totals["masks"] += len(job.masks)
        totals["interaction"] += estimates["masks"] > estimates["singles"]
        totals["directions"] += len(tails)
    totals["global"] = len({i for job in probes.entries for t in job.tails for i in t})
    result = {}
    for stage in ("local", "totals", "singles", "masks"):
        sizes = Counter()
        for k, row in rows.items():
            sizes.update(widths[k].price(row[stage]))
        result[stage] = sizes
    return dict(assigned=totals, stages=result, estimates=digest(encoded(rows)))
