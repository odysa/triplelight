"""Check every charged handoff against raw closure and the G15 replay."""
import argparse
from collections import Counter
from hashlib import sha256
import json

from .guarded_bridge_checks import _Audit, _Held, _Ordered, _subsequence
from .guarded_checks import compact, exhaustive, sampled
from .guarded_graph import MODES, MAX, fixture, scalar
from .guarded_rebase import Bounded, FullReplay, Rebase
from .guarded_retired import Retired
from .guarded_window import Window
from .guarded_window_cases import heavy, native


class _Mask(_Audit, Window):
    pass


class _Closed(_Audit, Retired):
    pass


class _Light(_Audit, Rebase):
    pass


class _Full(_Audit, FullReplay):
    pass


class _Bounded(_Audit, Bounded):
    pass


def _policies(data, job):
    yield "renew2", _Held(*data, **job, budget=2, refresh=True)
    for encoding in ("ef", "dense", "auto"):
        yield encoding, _Mask(*data, **job, encoding=encoding)
    yield "closed", _Closed(*data, **job)
    yield "full", _Full(*data, **job)
    yield "light", _Light(*data, **job)
    yield "bounded", _Bounded(*data, **job)
    yield "slack3", _Light(*data, **job, slack=3)


def price(s, q, light):
    received = s["resume_entries"]+s["reverse_fresh"]
    if (s["anchor_tests"] != s["reverse_fresh"]+s["nonanchor"]
            or light and s["resume_entries"] > 3*s["anchor_tests"]
            or s["epoch_classes"] > 2*q
            or s["epoch_slots"] > 4*q
            or s["replayed_entries"] > 4*received
            or s["promotion_headers"] > 16*received
            or s["support_memberships"] > s["promotion_headers"]
            or s["slot_memberships"] > 2*s["promotion_headers"]
            or s["retirement_entries"] > s["promotion_headers"]
            or s["cancel_reads"] > s["weak_probes"]
            or s["weak_probes"] > s["replayed_entries"]+s["reverse_fresh"]):
        raise ArithmeticError(("unpaid rebuild", q, received, s))


def _check_arm(engine, base, s, name):
    if (s["count"] != base.s["count"] or engine.log != base.log
            or s["calls"]-s["reused"] != base.s["calls"]-base.s["reused"]
            or not _subsequence(engine.order, base.order)):
        raise ArithmeticError(("count, event sequence or claim order changed", name, s))
    s["savings"] += base.s["calls"]-s["calls"]
    s["fewer"] += int(s["savings"] > 0)
    s["probes_removed"] += (base.s["horizon_probes"]+base.s["meet_probes"]
                            -s["horizon_probes"]-s["meet_probes"])
    if isinstance(engine, Rebase):
        price(s, len(engine.p.b.mass), name != "full")
    if not isinstance(engine, Window):
        return
    if (s["open_load"] > engine.slack*s["savings"]
            or s["closed_load"] > 4*s["forward_fresh"]
            or s["open_load"]+s["closed_load"] != s["mask_load"]
            or s["completion_diagonal"] > s["collision_tests"]
            or s["alias_rescans"] > s["forward_fresh"]):
        raise ArithmeticError(("unpaid mask", name, s))


def _run(data, job, detail=False):
    base = _Ordered(*data, **job)
    control = base.run()
    if control["count"] != scalar(*data, job["star"]):
        raise ArithmeticError(("literal closure differs from G15 replay", job))
    out = dict(combined=control)
    for name, engine in _policies(data, job):
        s = engine.run()
        _check_arm(engine, base, s, name)
        if name == "ef":
            encoded = engine.order
        if name in ("dense", "auto") and encoded != engine.order:
            raise ArithmeticError("mask representation changed decisions")
        if name == "full":
            all_tapes = engine.order
        elif name == "light" and engine.order != all_tapes:
            raise ArithmeticError("light reconstruction missed a qualified witness")
        elif name == "bounded":
            if s["calls"]-len(all_tapes) > 126*s["left"]+s["right"]:
                raise ArithmeticError("unpaid tail after early cutoff")
        out[name] = s
    if not detail:
        return out
    raw = json.dumps(base.log, separators=(",", ":")).encode("ascii")
    return dict(**job, chronology=sha256(raw).hexdigest(), arms=out)


def _audit(samples):
    totals = {}
    for data, job in samples:
        for name, s in _run(data, job).items():
            total = totals.setdefault(name, Counter())
            total.update(instances=1)
            total.update(s)
    return totals


def _series():
    for name, data, jobs in native():
        for job in jobs:
            yield dict(name=name, **_run(data, job, detail=True))


def _limits():
    maximum = (1 << 64)-1
    counts = Counter()
    for mode in MODES:
        job = dict(star=False, projection=mode, meeting=True)
        for overflow in (False, True):
            a = [(1, maximum)]
            b = [(2, maximum), (3, maximum), (4, maximum)]
            edges = [(1, 2), (5, 3), (6, 4)]
            if overflow:
                edges.append((1, 3))
            for tag, engine in _policies(fixture(edges, a, b), job):
                try:
                    s = engine.run()
                except OverflowError:
                    if not overflow:
                        raise
                    counts["declines"] += 1
                else:
                    if (overflow or not s["completion_fallback"]
                            or s["count"] != maximum*maximum or s["count"] > MAX):
                        raise ArithmeticError(("unsound mass guard", tag, mode, s))
                    counts["fallback"] += 1
    return counts


def _heavy():
    for k in range(3, 13):
        q = 1 << k
        rows = {}
        for name, engine in (("full", FullReplay), ("light", Rebase), ("bounded", Bounded)):
            s = engine(*heavy(q), star=False, meeting=True, projection="Marks").run()
            expected = (q+1)*{"full": k, "light": 3, "bounded": 0}[name]
            if (s["count"] != 1 or s["events"] != 6*q-2 or s["positive_entries"] != 4*q
                    or s["resume_entries"] != expected or s["closed_classes"] != q-1):
                raise ArithmeticError(("surviving reverse price", q, name, s))
            rows[name] = s
        yield dict(width=q, arms=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    run = parser.add_mutually_exclusive_group()
    run.add_argument("--profiles", action="store_true")
    run.add_argument("--heavy", action="store_true")
    parser.add_argument("--raw", action="store_true")
    args = parser.parse_args()
    if args.profiles or args.heavy:
        stream = _series() if args.profiles else _heavy()
        for row in stream if args.raw else compact(stream):
            print(json.dumps(row, sort_keys=True, separators=(",", ":")), flush=True)
    else:
        print(json.dumps(dict(exhaustive=_audit(exhaustive()), seed17=_audit(sampled()),
                              limits=_limits()), sort_keys=True, indent=2))
