"""Check synchronized late activation and a partial-row suspension ledger."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from .guarded_acquire import Acquired
from .guarded_acquire_cases import native, random_cases
from .guarded_bridge_checks import _Audit, _Ordered, _subsequence
from .guarded_checks import compact, exhaustive, sampled
from .guarded_graph import scalar
from .guarded_window_checks import _Light
from .guarded_window_cases import native as prior


class _Funded(_Audit, Acquired):
    pass


def _price(trial, always):
    s = trial.s
    purchase, finished = s["purchased_scale"], s["completed_scale"]
    final = trial.span+s["positive_entries"]
    meter = s["reused"] if trial.all_reuse else s["exposed"]
    if (s["calls"]-always.s["calls"] > s["exposed"]
            or s["exposed"] > min(s["reused"], (trial.rate+1)*final)
            or s["tail_exposure"] > finished
            or purchase > 2*final or trial.rate*purchase > 2*meter
            or s["active_ticks"] > purchase or finished > s["positive_entries"]
            or s["active_ticks"] < finished or s["activations"]-s["suspensions"] not in (0, 1)
            or s["suspensions"] != s["after_forward"]+s["after_reverse"]
            or s["restart_tests"] > purchase or s["epoch_classes"] > 3*purchase
            or s["resume_entries"] > 7*purchase or s["replayed_entries"] > 32*purchase
            or s["promotion_headers"] > 128*purchase
            or s["open_load"] > trial.slack*s["savings"]
            or s["closed_load"] > 4*s["positive_entries"]):
        raise ArithmeticError(("unfunded activation", trial.rate, s, always.s))


def _run(data, job, detail=False):
    base = _Ordered(*data, **job)
    control = base.run()
    expected = scalar(*data, job["star"])
    if expected != control["count"]:
        raise ArithmeticError("wrong baseline count")
    out = dict(combined=control)
    for slack in (1, 3):
        always = _Light(*data, **job, slack=slack)
        out[f"light{slack}"] = always.run()
        if (always.s["count"] != expected or always.log != base.log
                or not _subsequence(always.order, base.order)):
            raise ArithmeticError(("wrong always-on order", job, slack))
        for rate, all_reuse in ((1, False), (4, False), (1, True)):
            trial = _Funded(*data, **job, rate=rate, slack=slack, all_reuse=all_reuse)
            s = trial.run()
            if (s["count"] != expected or trial.log != base.log
                    or s["calls"]-s["reused"] != control["calls"]-control["reused"]
                    or not _subsequence(trial.order, base.order)
                    or not _subsequence(always.order, trial.order)):
                raise ArithmeticError(("chronology", job, data[1:], s))
            s["savings"] += control["calls"]-s["calls"]
            s["extra"] += s["calls"]-always.s["calls"]
            s["probes_removed"] += (base.s["horizon_probes"]+base.s["meet_probes"]
                                    -s["horizon_probes"]-s["meet_probes"])
            _price(trial, always)
            name = f"all{slack}" if all_reuse else f"slack{slack}x{rate}"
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
    for suite in (native, prior):
        for name, data, jobs in suite():
            for job in jobs:
                result = _run(data, job, detail=True)
                if name.startswith("chain-"):
                    _, n, width = name.split("-")
                    half = "after_reverse" if n == width else "after_forward"
                    s = result["arms"]["slack1x1"]
                    if s["during_settlement"] != 1 or s[half] != 1:
                        raise ArithmeticError(("expected half-round suspension", name, s))
                yield dict(name=name, **result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--profiles", action="store_true")
    mode.add_argument("--native", type=Path, nargs=2, metavar=("WORKER", "SCRATCH"))
    parser.add_argument("--raw", action="store_true")
    args = parser.parse_args()
    if args.native:
        from .guarded_native import replay
        worker, scratch = args.native
        replay(worker.resolve(), scratch, native())
    elif args.profiles:
        for row in _series() if args.raw else compact(_series()):
            print(json.dumps(row, sort_keys=True, separators=(",", ":")), flush=True)
    else:
        totals = dict(exhaustive=_audit(exhaustive()), seed17=_audit(sampled()),
                      seed1303=_audit(random_cases()))
        print(json.dumps(totals, sort_keys=True, indent=2))
