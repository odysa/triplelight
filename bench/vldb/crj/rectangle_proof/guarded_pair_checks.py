"""Verify companion certificates against raw closure and actual single-label calls."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from .guarded_acquire_cases import random_cases
from .guarded_bridge_checks import _Audit, _Ordered, _subsequence
from .guarded_checks import compact, exhaustive, sampled
from .guarded_graph import scalar
from .guarded_pair import Guarded, Pairs
from .guarded_pair_cases import native, padded
from .guarded_window_checks import _Light, _check_arm


class _Single(_Audit, Guarded):
    pass


class _Pair(_Audit, Pairs):
    pass


def _variants(data, job, slack):
    settings = dict(**job, slack=slack)
    yield "reserved", _Light(*data, **settings)
    yield "guarded", _Single(*data, **settings)
    yield "local", _Pair(*data, **settings, limit=None)
    yield "entry", _Pair(*data, **settings, local=False, renew=False)
    yield "last", _Pair(*data, **settings, local=False, last=True)
    yield "memo", _Pair(*data, **settings, local=False)
    for cap in (0, 1, 2):
        yield f"live{cap}", _Pair(*data, **settings, limit=cap)


def _charges(s):
    if (s["pair_late"]+s["pair_early"] != s["pair_clip"]
            or s["pair_records"] > s["pair_certificates"]
            or s["pair_certificates"]+s["pair_clip"] > s["mask_rows"]
            or s["pair_slots"] > 2*s["pair_certificates"]
            or s["pair_ranks"] > 2*s["pair_clip"]
            or s["pair_choices"] > 2*s["forward_fresh"]
            or s["pair_rows"] > 2*s["forward_fresh"]
            or s["pair_probes"] > s["forward_fresh"]+s["pair_rows"]
            or s["pair_memberships"] > 2*s["pair_targets"]+s["pair_choices"]
            or s["pair_targets"] > 2*(s["mask_load"]+s["pair_ranks"])):
        raise ArithmeticError(("companion charge escaped", s))


def _run(data, job, slack=1, detail=False):
    base = _Ordered(*data, **job)
    control = base.run()
    if control["count"] != scalar(*data, job["star"]):
        raise ArithmeticError("wrong baseline count")
    out = dict(combined=control)
    for name, trial in _variants(data, job, slack):
        s = trial.run()
        _check_arm(trial, base, s, name)
        if name == "guarded":
            solo = trial.order
        if isinstance(trial, _Pair):
            _charges(s)
            if not _subsequence(trial.order, solo):
                raise ArithmeticError(("added a primary claim", name, job, s))
        out[name] = s
    if not detail:
        return out
    raw = json.dumps(base.log, separators=(",", ":")).encode("ascii")
    return dict(**job, slack=slack, chronology=sha256(raw).hexdigest(), arms=out)


def _audit(samples):
    totals = {}
    for i, (data, job) in enumerate(samples):
        for name, s in _run(data, job, slack=3 if i % 5 == 1 else 1).items():
            total = totals.setdefault(name, Counter())
            total.update(instances=1)
            total.update(s)
    return totals


def _formula(rows, n, k):
    b = (n-1)//2
    v = n+(n-1)*(b+1)
    clipped = 3*n-k-1+(k-1)*b
    work = 14*n+2*b*(k-1)-2*k-6
    for name, s in rows.items():
        if s["events"] != work:
            raise ArithmeticError(("paid event discrepancy", n, k, name, s))
        if name in ("reserved", "combined"):
            claims = v if name == "reserved" and n % 2 == 0 else n*n
        elif name in ("guarded", "entry") or name == "last" and k > 1:
            claims = v
        elif name in ("memo", "last"):
            claims = clipped+b-1
        else:
            claims = clipped
        if name.startswith("live") or name == "memo" or name == "last" and k == 1:
            walks = 2*b*k+n-k-1
            if s["pair_late"] != n-k-1 or s["pair_records"] != k:
                raise ArithmeticError(("late hit discrepancy", n, k, name, s))
        else:
            walks = 0 if name == "combined" or name == "reserved" and n % 2 else 2*b*(n-1)
        if s["calls"] != claims or s["carried_tests"] != walks:
            raise ArithmeticError(("wrong order formula", n, k, name, claims, walks, s))


def _small():
    checks = Counter()
    for n in range(4, 21):
        for k in range(1, n):
            rows = _run(padded(n, k), dict(star=False, meeting=True, projection="Marks"))
            _formula(rows, n, k)
            checks.update(instances=1, variants=len(rows))
    return checks


def _series():
    for name, data, jobs in native():
        for job in jobs:
            for slack in (1, 3):
                result = _run(data, job, slack, True)
                if name.startswith("padded-") and slack == 1:
                    _, n, k = name.split("-")
                    _formula(result["arms"], int(n), int(k))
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
        totals = dict(formula=_small(), exhaustive=_audit(exhaustive()),
                      seed17=_audit(sampled()), seed1303=_audit(random_cases()))
        print(json.dumps(totals, sort_keys=True, indent=2))
