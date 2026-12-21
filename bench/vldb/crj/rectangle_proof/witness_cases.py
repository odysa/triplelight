"""Cyclic identity, refusal, exact event and dynamic lower-bound witnesses."""
from collections import Counter
from fractions import Fraction
from functools import partial
from itertools import product
import json

from .reserve import MAX
from .walks import Snapshot
from .witness_audit import Audit, Price, Watch
from .witness_checks import _check, reference
from .witness_join import solve
from .witness_shapes import chronology, overlap, overlap_prices, uncertain


def _special():
    left = {1: 2, 3: 4, 5: 7, 9: 3, 15: 4}
    right = {1: 11, 3: 3, 5: 4, 7: 6, 9: 3, 15: 11}
    for name, edges in (
        ("absent", []), ("empty", []), ("loops", [(x, x) for x in range(10)]),
        ("unnamed", [(1, 0), (0, 2), (2, 1), (3, 0), (5, 6), (6, 5), (6, 7)]),
        ("disconnected", [(1, 2), (2, 3), (3, 4), (5, 6), (6, 7), (7, 8)]),
    ):
        yield name, (Snapshot(range(10), edges, known=name != "absent"), left, right)
    yield "empty_axis", (Snapshot((1,), [(1, 1)]), left, {})


def targeted():
    totals = Counter()
    for name, data in _special():
        for inverse, order in product((False, True), ("plus", "star", "ends")):
            if not data[0].known and order == "ends":
                continue
            sweep, identity = "ends" if order == "ends" else "row", order == "star"
            _check(data, sweep, identity, inverse, totals, broad=True)
            count, _, events = reference(data, sweep, identity, inverse, (1, 4))
            for cap in range(len(events)+2):
                watch = Watch(data[0])
                trial = solve(watch, *data[1:], order=sweep, star=identity, cap=cap,
                              inverse=inverse, mode="memo")
                paid = min(len(events), cap//2*2)
                if (trial["paid"] != paid or watch.log != events[:paid]
                        or trial["count"] != (count if paid == len(events) else None)):
                    raise ArithmeticError(("partial answer or event", cap, name))
                totals.update(caps=1, refusals=paid < len(events))
    return totals


def limits():
    graph = Snapshot([1, 2], [(1, 1)])
    cases = Counter()
    for order, star in (("row", False), ("row", True), ("ends", False)):
        options = dict(order=order, star=star)
        if solve(graph, {1: MAX}, {1: 1}, **options)["count"] != MAX:
            raise ArithmeticError("maximum count")
        cases["max"] += 1
        for left, right, error in (
                ({1: MAX}, {1: 2}, OverflowError), ({1: MAX+1}, {1: 1}, ValueError),
                ({1: 1}, {1: 0}, ValueError), ({2: 1, 1: 1}, {1: 1}, ValueError)):
            try:
                solve(graph, left, right, **options)
            except error:
                cases[error.__name__] += 1
            else:
                raise ArithmeticError("invalid contract accepted")
    return cases


def pressure():
    output = []
    for n, d in product((3, 6, 10), (1, 2, 4, 8)):
        data = overlap(n, d)
        formula = overlap_prices(n, d)
        count, opt, events = reference(data, "row", False, False, None)
        if (count != n*n or opt != formula["event_opt"] or len(events) != formula["events"]
                or events != list(chronology(n, d))):
            raise ArithmeticError(("wrong overlap optimum", n, d))
        audit = Price()
        trial = solve(*data, order="row", roster=partial(Audit, audit=audit))
        if trial["dynamic_opt"] != formula["owner_opt"] or audit.minimum != trial["dynamic_opt"]:
            raise ArithmeticError(("wrong orientation optimum", n, d))
        output.append(dict(n=n, d=d, cut=opt, dynamic=audit.minimum, audit=audit.work))
    return output


def _degrees(g):
    return tuple(tuple(len(edges.get(v, ())) for v in sorted(g.nodes)) for edges in g._edges)


def uncertainty():
    output = []
    for d in range(2, 13):
        charges = []
        for choice in range(d):
            data = uncertain(d, choice)
            g, a, b = data
            count, opt, events = reference(data, "row", False, False, None)
            audit, watch = Price(), Watch(g)
            trial = solve(watch, a, b, order="row", roster=partial(Audit, audit=audit))
            common = _degrees(g), events[:-2]
            if choice and common != previous:
                raise ArithmeticError("choice leaked")
            previous = common
            if (audit.minimum != 1 or audit.maximum != d or audit.fair != Fraction(2*d-1, d)
                    or trial["dynamic_opt"] != 1 or opt != 2*d+2 or count != 3
                    or events != watch.log or len(events) != 2*d+4):
                raise ArithmeticError(("wrong sharp example", d, choice))
            charges.append(trial["tail_scans"])
        if charges != [2, 1]+[2]*(d-2):
            raise ArithmeticError("unexpected deterministic price")
        output.append(dict(d=d, cut=opt, dynamic=audit.minimum, charges=charges,
                           fair=str(audit.fair), paid=trial["paid"]))
    return output


if __name__ == "__main__":
    print(json.dumps(dict(targeted=targeted(), limits=limits(), pressure=pressure(),
                          uncertainty=uncertainty()), indent=2, sort_keys=True))
