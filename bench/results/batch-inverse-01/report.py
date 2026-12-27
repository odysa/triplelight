"""Render one requested view only after both archives pass the independent audit."""
import argparse
import csv
from fractions import Fraction
from itertools import combinations
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit import Contrast, COUNTS, TIMERS, aggregate, audit, median
from evidence import COLUMNS, check


def contrasts(panel):
    for reference, arm in combinations(panel.arms, 2):
        yield Contrast(panel, arm, reference)


def summary(c, group, subset):
    """Keep exact elapsed time and both weighting rules in every row."""
    a = c.compare(subset)
    directions = [c.directions[i] for i in subset]
    reversals = sum({c.directions[i].label, c.directions[i+1].label} == {"win","loss"}
                    for i in subset if i % 2 == 0 and i+1 in subset)
    return dict(**c.tags, group=group, count=len(subset),
                wins=a["wins"], losses=a["losses"], ties=a["ties"], flips=reversals,
                block_gmean=a["block_ratio"], summed_ratio=a["total_ratio"],
                block_ns=a["ns"], reference_ns=a["ref_ns"], delta_ns=a["delta"],
                worst=a["worst"], max_delta_ns=max(d.delta for d in directions),
                min_delta_ns=min(d.delta for d in directions),
                single_invalid=a["single_invalid"], pair_invalid=a["pair_invalid"],
                block_invalid=a["block_invalid"])


def overview(p):
    g = p.groups()
    yield summary(Contrast(p, p.arms[5], "cross"), "all", g["all"])
    if not p.routes:
        # A115 has two layouts and two kernels. Never compare a timer to a different process.
        for arm, base in (("interval","direct"), ("lift","direct-lift"),
                          ("direct-lift","direct"), ("lift","interval")):
            yield summary(Contrast(p, arm, base), "all", g["all"])
    else:
        c = Contrast(p, "band-lift", "band")
        for name in ("all", "band_matrix", "band_other"):
            yield summary(c, name, g[name])


def strata(p):
    groups = p.groups()
    for c in contrasts(p):
        for name, subset in groups.items():
            yield summary(c, name, subset)


def omissions(p):
    groups = p.groups()
    for c in contrasts(p):
        for name in ("all", "band_matrix") if p.routes else ("all",):
            full = c.compare(groups[name])
            for drop in c.drop(groups[name]):
                removed = full["delta"]-drop["delta"]
                if p.routes:
                    check(removed == drop["dropped_delta"], "omission sign")
                yield dict(**c.tags, group=name, excluded=drop["excluded"],
                           count=drop["requests"], block_gmean=drop["block_ratio"],
                           summed_ratio=drop["total_ratio"], block_ns=drop["ns"],
                           reference_ns=drop["ref_ns"], delta_ns=drop["delta"],
                           removed_delta_ns=removed, wins=drop["wins"], losses=drop["losses"],
                           ties=drop["ties"], single_invalid=drop["single_invalid"],
                           pair_invalid=drop["pair_invalid"], block_invalid=drop["block_invalid"])


def directions(p):
    for c in contrasts(p):
        candidate, reference = (p.cells[c.tags[k]] for k in ("arm", "reference"))
        for q, d in enumerate(c.directions):
            delta = [x[2]-y[2] for x,y in zip(candidate[q], reference[q], strict=True)]
            check(sum(delta) == d.delta, "signed round total")
            num, den = d.sums[2]
            details = {}
            for i, name in enumerate(TIMERS):
                details[name+"_median"] = d.ratios[i]
                details[name+"_zeros"], details[name+"_reference_zeros"] = d.zeros[i]
            yield dict(**c.tags, family=p.families[q], route=p.routes[q] if p.routes else None,
                       **details, result=d.label, block_ns=num, reference_ns=den,
                       summed_ratio=Fraction(num,den), delta_ns=d.delta,
                       min_round_delta_ns=min(delta), median_round_delta_ns=median(delta),
                       max_round_delta_ns=max(delta), round_wins=sum(v<0 for v in delta),
                       round_losses=sum(v>0 for v in delta), round_ties=delta.count(0))


def zeros(p):
    for r,q,seat,arm,first,*times in p.turns:
        for ns, name, count in zip(times[:3], TIMERS, COUNTS, strict=True):
            if not ns:
                yield dict(panel=p.label, family=p.families[q], round=r, seat=seat,
                           arm=arm, pair_first=first, interval=name, calls=count, ns=ns)


def turns(p):
    for t in p.turns:
        yield dict(panel=p.label, family=p.families[t[1]], **dict(zip(COLUMNS, t, strict=True)))


def clocks(p):
    for arm in p.arms:
        for q, rounds in enumerate(p.cells[arm]):
            for k, count in enumerate(COUNTS):
                row = aggregate([cells[k] for cells in rounds], count)
                yield dict(panel=p.label, family=p.families[q], arm=arm,
                           route=p.routes[q] if p.routes else None, **row)


def sizes(p):
    for arm, (wire, retained) in zip(p.arms, p.sizes, strict=True):
        yield dict(panel=p.label, arm=arm, wire_bytes=wire, retained_bytes=retained)


VIEWS = {
    "overview": (overview, (30, 24)),
    "clocks": (clocks, (2592,2592)),
    "strata": (strata, (840, 1140)),
    "directions": (directions, (2160, 2160)),
    "omissions": (omissions, (1080, 1305)),
    "turns": (turns, (10368, 10368)),
    "zeros": (zeros, (399, 500)),
    "sizes": (sizes, (36, 36)),
}


def records(versions, name):
    convert, expected = VIEWS[name]
    for v, panels, count in zip(("A115","A116"), versions, expected, strict=True):
        result = []
        for p in panels:
            check(p.version == v, "release assignment")
            result.extend(dict(experiment=v, **r) for r in convert(p))
        check(len(result) == count, "output denominator")
        yield from result


def render(versions, name, stream):
    # No progress or partial table on a failed archive or view validation.
    rows = list(records(versions, name))
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    for row in rows:
        check(row.keys() == rows[0].keys(), "output shape")
        writer.writerow({k: format(float(v), ".15g") if isinstance(v, (Fraction, float)) else v
                         for k, v in row.items()})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--view", choices=tuple(VIEWS), default="overview")
    args = cli.parse_args()
    render([audit(v) for v in ("A115","A116")], args.view, sys.stdout)
