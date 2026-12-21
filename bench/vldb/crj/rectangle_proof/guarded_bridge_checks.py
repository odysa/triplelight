"""Replay held bridge policies against literal counts and combined order."""
import argparse
from array import array
from collections import Counter
from hashlib import sha256
import json

from .guarded_adaptive import Adaptive
from .guarded_bridge import Bridge, Frozen
from .guarded_bridge_cases import native
from .guarded_checks import compact, exhaustive, sampled
from .guarded_graph import scalar
from .guarded_holes import Completion
from .guarded_scan import Control
from .guarded_support import FROZEN, RULES


class _Audit:
    def run(self):
        self.order = array("Q")
        return super().run()

    def claim(self, row, col):
        self.order.append(row.rank*len(self.p.b.slots)+col.rank)
        return super().claim(row, col)


class _Ordered(_Audit, Control):
    pass


class _Finish(_Audit, Completion):
    pass


class _Held(_Audit, Bridge):
    pass


class _Frozen(_Audit, Frozen):
    pass


class _Funded(_Audit, Adaptive):
    pass


def _variants(data, job):
    for budget in (1, 2):
        yield f"direct{budget}", _Finish(*data, **job, budget=budget)
        for rule in RULES:
            engine = _Frozen if rule in FROZEN else _Held
            yield f"{rule}{budget}", engine(*data, **job, budget=budget, rule=rule)
        yield f"both{budget}", _Held(*data, **job, budget=budget, direct=True)
        yield f"full{budget}", _Held(*data, **job, budget=budget, rule="table", direct=True)
        yield f"renew{budget}", _Held(*data, **job, budget=budget, refresh=True)
        for rate in (1, 4):
            yield f"fund{budget}x{rate}", _Funded(*data, **job, budget=budget,
                                                 rate=rate, audit=bound)
        yield f"fresh{budget}", _Funded(*data, **job, budget=budget, distinct=True, audit=bound)


def _checks(data, job, *, detail=False):
    expected = scalar(*data, job["star"])
    base = _Ordered(*data, **job)
    control = base.run()
    if control["count"] != expected:
        raise ArithmeticError("combined disagrees with literal bag closure")
    if job["meeting"] and (control["calls"]-control["reused"] >
                           3*control["positive_entries"]+control["tape_slots"]):
        raise ArithmeticError("uncharged paid cell")
    out = dict(combined=control)
    table = union = renewed = None
    for tag, engine in _variants(data, job):
        s = engine.run()
        if (s["count"] != expected or engine.log != base.log
                or s["calls"]-s["reused"] != control["calls"]-control["reused"]
                or not _subsequence(engine.order, base.order)):
            raise ArithmeticError(("answer, paid chronology or call subsequence", tag, job, s))
        if tag.startswith("table"):
            table = engine.order
        elif tag.startswith("sketch") and engine.order != table:
            raise ArithmeticError("missing sparse nomination")
        elif tag.startswith("both"):
            union = engine.order
        elif tag.startswith("full") and engine.order != union:
            raise ArithmeticError("missing combined nomination")
        elif tag.startswith("renew"):
            if not _subsequence(engine.order, table):
                raise ArithmeticError("refresh added a call")
            if (renewed is not None and len(base.p.b.mass) > 2
                    and not _subsequence(engine.order, renewed)):
                raise ArithmeticError(("more witnesses increased service", job))
            renewed = engine.order
        elif tag.startswith(("fund", "fresh")):
            scale = engine.span+s[engine.meter]
            if (not _subsequence(renewed, engine.order)
                    or s["active_ticks"]+s["idle_ticks"] != s[engine.meter]
                    or s["active_ticks"] > s["purchased_scale"]
                    or s["completion_diagonal"] > s["collision_tests"]
                    or s["purchased_scale"] > 2*scale
                    or engine.rate*s["purchased_scale"] > 2*s["reused"]
                    or s["calls"]-len(renewed) > (2+engine.rate)*scale):
                raise ArithmeticError(("broken interval price", job, tag, s))
        if tag.startswith(("both", "sketch", "renew")) and engine.support:
            bound(engine.support)
        s["fewer"] += int(s["calls"] < control["calls"])
        s["claim_savings"] += control["calls"]-s["calls"]
        s["probe_savings"] += (control["horizon_probes"]+control["meet_probes"]
                               -s["horizon_probes"]-s["meet_probes"])
        out[tag] = s
    if not detail:
        return out
    raw = json.dumps(base.log, separators=(",", ":")).encode("ascii")
    return dict(**job, chronology=sha256(raw).hexdigest(), arms=out)


def _subsequence(small, large):
    source = iter(large)
    return all(v in source for v in small)


def bound(service):
    s, r, d, q = service.s, service.n, service.need, service.q
    if (s["owner_records"]*service.threshold > r
            or s["replayed_entries"] > 4*r
            or s["replayed_classes"]*d > 3*q*r
            or s["weak_capacity"]*d > 4*r
            or s["weak_peak"] > s["weak_capacity"]
            or s["support_memberships"] != q*s["nominated"]
            or s["gap_memberships"]*d > q*r
            or s["cancel_copies"] > s["cancel_reads"]
            or s["cancel_reads"] > s["weak_probes"]
            or s["weak_probes"] > s["replayed_entries"]+r):
        raise ArithmeticError(("logical cost bound breached", r, q, s))


def _audit(samples):
    totals = {}
    for data, job in samples:
        for name, s in _checks(data, job).items():
            total = totals.setdefault(name, Counter())
            total.update(instances=1)
            total.update(s)
    return totals


def _series():
    for name, data, jobs in native():
        for job in jobs:
            yield dict(name=name, **_checks(data, job, detail=True))


def _limits():
    from .guarded_graph import fixture, MAX, MODES

    maximum = (1 << 64)-1
    counts = Counter()
    b = [(2, maximum), (3, maximum), (4, maximum)]
    for mode in MODES:
        job = dict(star=False, projection=mode, meeting=True)
        for overflow in (False, True):
            a = [(1, maximum)]
            edges = [(1, 2), (5, 3), (6, 4)]
            if overflow:
                edges.append((1, 3))
            for tag, engine in _variants(fixture(edges, a, b), job):
                try:
                    s = engine.run()
                except OverflowError:
                    if not overflow:
                        raise
                    counts["declines"] += 1
                else:
                    if (overflow or not tag.startswith(("fund", "fresh")) and not s["completion_fallback"]
                            or s["count"] != maximum*maximum or s["count"] > MAX):
                        raise ArithmeticError(("unsound mass guard", tag, mode, s))
                    counts["fallback"] += 1
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profiles", action="store_true")
    parser.add_argument("--raw", action="store_true")
    args = parser.parse_args()
    if args.profiles:
        for row in _series() if args.raw else compact(_series()):
            print(json.dumps(row, sort_keys=True, separators=(",", ":")), flush=True)
        return
    totals = dict(exhaustive=_audit(exhaustive()), seed17=_audit(sampled()), limits=_limits())
    print(json.dumps(totals, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
