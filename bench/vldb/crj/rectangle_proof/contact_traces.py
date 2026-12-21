"""Replay contact certificates or retained fallthrough against native weighted traces."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path

from ..oracle.cut import minimum
from .probe_traces import _Replay
from .rectangle_checks import _staircase
from .traces import _expect
from .weighted_traces import _input, validate


def _first(job, role):
    return {root: v for _, _, _, tag, root, k, v, _ in job.events if tag == "fr"[role] and k == 1}


def _prepare(job, rows, columns, pair, live):
    for s, t in zip(rows, columns):
        job.match(pair(s, t))
    first = _first(job, job.anchor)
    remaining = set(columns)
    counts = dict(visits=0, retired=0, unopened=0, reverse_pairs=0)
    for s in rows[len(columns):]:
        for t in columns:
            # Explicit small-product scan, independent of both the sampled
            # representatives and the dynamic list of unexhausted cursors.
            candidate = pair(s, t)
            if live:
                if t not in remaining:
                    continue
                counts["visits"] += 1
                p = job._paths(candidate)[job.anchor]
                k = job._depths(candidate)[job.anchor]
                if p.done(k):
                    counts["retired"] += 1
                    remaining.remove(t)
                    continue
                if p.reaches(s, k):
                    continue
            elif first[t] is None or first[t] == s:
                continue
            job.extra(candidate)
            break
        else:
            if live:
                counts["unopened"] += 1
                counts["reverse_pairs"] += sum(job._answer(pair(s, t))[1] for t in columns)
    return counts


def _exceptions(job, rows, columns, pair):
    first = _first(job, job.row)
    right = _first(job, job.anchor)
    buckets = {}
    for t in columns:
        if right[t] is not None:
            buckets.setdefault(right[t], []).append(t)
    return [pair(s, t) for s in rows if first.get(s) is not None
            for key, group in buckets.items() if key not in (s, first[s])
            for t in group if t != first[s]]


def _certificate(job, rows, columns, pair, live):
    left = _first(job, job.row)
    right = {t: v for t, v in _first(job, job.anchor).items() if v is not None}
    counters = Counter()
    complete = True
    for s in rows:
        if s not in left:
            if live:
                if any(job._answer(pair(s, t)) is None for t in columns):
                    raise ArithmeticError("unprobed row has no reverse proof")
                counters["skipped"] += 1
                continue
            if any(v != s for v in right.values()):
                counters["skipped"] += 1
                complete = False
                continue
        if s in left and left[s] is None:
            continue
        contribution = Counter()
        for t, r in right.items():
            if r == s:
                contribution["direct"] += 1
            elif r == left.get(s):
                contribution["meet"] += 1
            elif t == left.get(s):
                contribution["single"] += 1
            else:
                complete = False
                break
        else:
            counters["included"] += 1
            counters.update(contribution)
    return complete, counters


def _trial(data, ordinal, sweep, mode, factors, stats, plan, log, trace, *, policy):
    live = policy != "sample"
    graph, distinct, bag_size, scalar, inverse = _input(data, ordinal, sweep, factors, plan)
    m, n = map(len, distinct)
    transpose = m < n
    rows, columns = distinct[::-1] if transpose else distinct
    job = _Replay(graph, inverse, transpose)

    def pair(s, t):
        return (t, s) if transpose else (s, t)

    extras = _prepare(job, rows, columns, pair, live)
    certified, counters = _certificate(job, rows, columns, pair, live)
    first = [v for v in _first(job, job.anchor).values() if v is not None]
    prefix = dict(transposed=transpose, matched=len(columns), probes=job.extras, reserved=job.reserved,
                  redeemed=job.redeemed, live_columns=len(first), groups=len(set(first)),
                  events=len(job.events), edges=sum(e[6] is not None for e in job.events),
                  bulk=m * n if certified else 0)
    for field in ("direct", "meet", "single", "included", "skipped"):
        prefix[field] = counters[field]

    cells = [pair(s, t) for s, t in product(rows, columns)]
    if "contact_policy" in log or live:
        prefix.update(policy=policy, **extras)
        if log["contact_index_declined"] or (log["contact_index_bytes"] > 0) != (policy == "groups" and not certified):
            raise ValueError("missing grouping index or unexpected allocation")
    visited = [] if certified else cells
    if policy == "groups":
        visited = _exceptions(job, rows, columns, pair)
        prefix["bulk"] = len(cells) - len(visited)
        if (not visited) != certified:
            raise ArithmeticError("inconsistent exception eligibility")
    closure = graph.closure(distinct[0], True, inverse)
    for key in set(cells) - set(visited):
        proof = job._answer(key)
        if proof is None or proof[1] != (key[1] in closure[key[0]]):
            raise ArithmeticError("bulk certificate hides an unresolved or wrong answer")
    decisions = [job.resolve(key) for key in visited]
    if any(answer != (t in closure[s]) for _, s, t, _, answer in decisions):
        raise ArithmeticError("residual sign differs from independent transitive closure")
    expected = dict(v=1, strategy=mode, plus=True, inverse=inverse, predicate_known=True,
                    pairs=visited, events=job.events, decisions=decisions, zero=[])
    for field, value in expected.items():
        _expect(value, trace[field], "trace " + field)
    fields = dict(eligible=True, fallback=False, plus=True, inverse=inverse, strategy=mode,
                  sources=m, targets=n, rows=bag_size, pairs=len(visited),
                  events=len(job.events), seeks=len(job.events), rounds=job.rounds,
                  edges=sum(e[6] is not None for e in job.events),
                  contact="certified" if certified else "meeting")
    fields.update({"contact_" + k: v for k, v in prefix.items()})
    for field, value in fields.items():
        _expect(value, log[field], "dispatch " + field)
    for field, value in dict(count=scalar, sources=m, targets=n,
                             bulk=prefix["bulk"], scanned=len(visited)).items():
        _expect(value, stats[field], "stats " + field)

    certs = {p: _staircase(graph, set(), *p, True, inverse, "meeting") for p in cells}
    exact = minimum(certs).cost
    packing = job.packing(certs)
    if not packing <= exact <= len(job.events) <= 2 * packing:
        raise ArithmeticError("bad retained-prefix charges")
    return dict(count=scalar, optimum=exact, packing=packing, **fields)


def audit(directory, *, policy):
    def inspect(*args):
        return _trial(*args, policy=policy)

    return validate(directory, checker=inspect, extra=("hub",), modes=("meeting",), key="contact")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private", type=Path)
    parser.add_argument("--policy", choices=("sample", "live", "groups"), default="sample")
    args = parser.parse_args()
    print(json.dumps(audit(args.private, policy=args.policy), indent=2, sort_keys=True))
