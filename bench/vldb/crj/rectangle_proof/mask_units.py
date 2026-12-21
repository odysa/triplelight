"""Replay native rank-mask probes, including failed table growth and release boundaries."""
import argparse
from functools import lru_cache
from itertools import product
import json
from pathlib import Path
import re

from .activation_dispatch import fields as empty_frontier
from .contact_traces import _certificate, _first, _prepare
from .probe_traces import _Replay
from .rank_dispatch import MASKED, replay
from .rank_shapes import complement
from .ranked import evaluate
from .traces import _expect
from .walks import Snapshot


def sparse(n):
    if n < 3:
        raise ValueError("too few columns")
    left = [(3 + i, 1) for i in range(n)]
    right = [(3 + n + i, 1) for i in range(n)]
    edges = [(s, 1) for s, _ in left] + [(1 if j < n - 1 else 2, t)
                                         for j, (t, _) in enumerate(right)]
    return (Snapshot(range(1, 3 + 2 * n), edges), left, right), 2 * n + 2


@lru_cache(None)
def predict(n, period, inverse, policy, memo_stop=None, rank_stop=None, release=None, declined=False):
    (g, a, b), optimum = sparse(n) if period is None else complement(n, period)
    if inverse:
        a, b = b, a
    rows, columns = [s for s, _ in a], [t for t, _ in b]
    closure = g.closure(rows, True, inverse)
    count = sum(t in closure[s] for s in rows for t in columns)
    job = _Replay(g, inverse, False)
    pair = lambda s, t: (s, t)
    prelude = _prepare(job, rows, columns, pair, True)
    complete, counters = _certificate(job, rows, columns, pair, True)
    if complete:
        raise ArithmeticError("expected residual work")
    prelude.update({k: counters[k] for k in ("included", "direct", "meet", "single", "skipped")})
    prelude.update(policy=policy, groups=len(set(_first(job, job.anchor).values())),
                   events=len(job.events), edges=sum(e[6] is not None for e in job.events),
                   matched=n, probes=job.extras, reserved=job.reserved, redeemed=job.redeemed,
                   transposed=False, live_columns=n, index_declined=declined, jump_limited=False)
    if declined:
        visited = list(product(rows, columns))
        decisions = [job.resolve(key) for key in visited]
        fields = {"contact_" + k: v for k, v in empty_frontier().items()}
    else:
        visited, decisions, fields = replay(job, rows, columns, closure, policy,
                                            memo_stop=memo_stop, rank_stop=rank_stop, release=release)
    prelude["bulk"] = n * n - len(visited)
    trace, baseline = [], []
    run = evaluate(g, a, b, inverse=inverse, trace=trace, decisions=baseline, guard="dense")
    actual = [(s, t, yes) for _, s, t, _, yes in decisions]
    purchases = [("fr".index(role), root, v, end) for _, _, _, role, root, _, v, end in job.events]
    if trace != purchases or run.count != count or not optimum <= run.events <= 2 * optimum:
        raise ArithmeticError("advance schedule, count or retained price changed")
    if any((t in closure[s]) != value for s, t, value in actual):
        raise ArithmeticError("wrong explicit decision")
    if not declined and release is None and rank_stop is None and actual != baseline:
        raise ArithmeticError("lookup-only policy changed the visit order")
    checks = dict(v=1, strategy="meeting", eligible=True, rows=n*n, sources=n, targets=n,
                  pairs=len(visited), plus=True, inverse=inverse, predicate_known=True,
                  events=len(purchases), edges=sum(v is not None for _, _, v, _ in purchases),
                  seeks=len(purchases), rounds=job.rounds, fallback=False, contact="meeting")
    checks.update({"contact_" + k: v for k, v in prelude.items()})
    checks.update(fields)
    return checks, optimum, count


def _trial(n, period, inverse, policy, log, cap=None, result=None, jump_origin=None):
    if cap is not None:
        if log["peak_bytes"] > cap:
            raise ArithmeticError("reported pressure peak exceeded cap")
        if result == "none":
            if not log["fallback"] or log["contact"] != "refused" or log["pairs"]:
                raise ArithmeticError("unexpected empty answer")
            if log["events"] != 2 * log.get("contact_matched", 0) or log["events"] != log["edges"]:
                raise ArithmeticError("unexpected refusal prefix")
            return dict(n=n, period=period, cap=cap, status="refused",
                        reported={k: v for k, v in log.items() if not k.endswith("_ns")})
    memo_stop = log["mask_fills"] if log.get("mask_limited") else None
    rank_stop = log.get("rank_limited_at")
    release = log.get("rank_released_calls")
    if cap is None and any(v is not None for v in (memo_stop, rank_stop, release)):
        raise ArithmeticError("unexpected limit in unbounded fixture")
    declined = log["contact_index_declined"]
    checks, opt, count = predict(n, period, inverse, policy, memo_stop, rank_stop, release, declined)
    expected = checks.copy()
    if cap is not None:
        _expect(count, int(result), "pressure scalar")
    if policy == "switch" and period is None and not declined:
        # Infer the fixed pre-directory footprint from this fixture's
        # highest cap. Logical growth may temporarily hold both buffers.
        room = cap - jump_origin - expected["rank_bytes"]
        old = 0
        for size in (16, 32, 64, 128, 256, 512):
            if old + size > room:
                break
            old = size
        if not old:
            raise ArithmeticError("an uncached first link would change the hop count")
        expected.update(contact_jump_bytes=old, contact_jump_limited=(old < 512))
    for k, want in expected.items():
        _expect(want, log[k], f"{n} {period} {inverse} {policy} {cap} {k}")
    if {k for k in log if k.startswith("mask_")} != {k for k in expected if k.startswith("mask_")}:
        raise ArithmeticError("unexpected mask counters")
    return dict(n=n, period=period, optimum=opt, cap=cap, expected_count=count,
                observed_peak=log["peak_bytes"],
                status="conditional" if cap is not None else "unbounded", **expected)


def verify(capture):
    shapes = [(n, period) for n in (16, 127, 128) for period in (2, 8)]
    shapes += [(16, 0), (128, 0)]
    expected = {(n, p, inv, mode) for (n, p), inv, mode in product(shapes, (False, True), ("bits", *MASKED))}
    observed, pressure, early = {}, {}, []
    jump_origin = None
    for line in capture.read_text().splitlines():
        prefix, _, record = line.partition("{")
        head = re.search(r"(contact_masks|contact_mask_limit|contact_mask_sparse) (\d+) (.*) $", prefix)
        if not record or not head:
            continue
        kind, n, rest = head.groups()
        n = int(n)
        log = json.loads("{" + record)
        policy = log.get("contact_policy")
        if kind == "contact_masks":
            period, sweep = rest.split()
            key = n, int(period), sweep == "Column", policy
            if key not in expected or key in observed or sweep not in ("Column", "Row"):
                raise ValueError(f"unexpected mask unit {key}")
            observed[key] = _trial(*key, log)
        else:
            args = rest.split()
            period = int(args[0]) if kind == "contact_mask_limit" else None
            cap, count = int(args[-2]), args[-1]
            if policy is None:
                if cap + 1 != log["factor_request"] or count != "none" or log["events"]:
                    raise ArithmeticError("expected refusal before plan activation")
                early.append(_trial(n, period, False, policy, log, cap, count))
                continue
            key = n, policy, cap
            if key in pressure or policy not in MASKED:
                raise ValueError(f"unexpected pressure unit {key}")
            if period is None and policy == "switch" and jump_origin is None:
                if log["contact_jump_limited"] or log["rank_limited"] or log["peak_bytes"] != cap:
                    raise ArithmeticError("unrestricted switch trial must precede its pressure trials")
                jump_origin = cap - 768 - log["rank_bytes"]
            pressure[key] = _trial(n, period, False, policy, log, cap, count, jump_origin)
    if observed.keys() != expected:
        raise ValueError(f"incomplete mask controls {expected - observed.keys()}")
    for policy in MASKED:
        top = observed[128, 2, False, policy]["observed_peak"]
        for delta in (0, 1, 64, 128, 256, 512, 1024, 2048, 4096, 8192, 16384):
            if (128, policy, top - delta) not in pressure:
                raise ValueError(f"missing {policy} pressure deficit {delta}")
    if len(early) != 4 or len(pressure) != 80:
        raise ValueError("incomplete refusal or pressure matrix")
    for policy in MASKED:
        sparse_caps = [cap for n, mode, cap in pressure if n == 80 and mode == policy]
        top = max(sparse_caps)
        if set(sparse_caps) != {top - d for d in (0, 1, 128, 256, 512, 1024, 2048, 4096)} | {45568}:
            raise ValueError("incomplete sparse mask controls")
    return dict(controls=[observed[key] for key in sorted(observed)], early_refusals=early,
                switch_origin=jump_origin, pressure=[pressure[key] for key in sorted(pressure)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    print(json.dumps(verify(parser.parse_args().capture), sort_keys=True))
