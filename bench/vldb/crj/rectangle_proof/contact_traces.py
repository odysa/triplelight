"""Replay contact certificates or retained fallthrough against native weighted traces."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path

from ..oracle.cut import minimum
from . import activation_dispatch, rank_dispatch, rent, transfer
from .probe_traces import _Replay
from .rectangle_checks import _staircase
from .traces import _expect
from .weighted_traces import _input, validate


WINDOW_CONTROLS = ("sorted", "window", "compact")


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


def _retire(job, rows, columns, candidates, closure):
    # Explicitly inspect every skipped cell on tiny traces. A skipped cell
    # must be settled by an already exhausted role before visiting it.
    first = _first(job, job.row)
    later = {s: i for i, s in enumerate(rows) if first.get(s) is not None}
    prepaid = Counter()
    closed, unlinked = set(), set()
    fields = Counter(forward_pairs=0, future_pairs=0, replaced_pairs=0, negative_pairs=0)
    visited, decisions = [], []
    for key in candidates:
        s, t = key[job.row], key[job.anchor]
        if s in closed or t in unlinked:
            answer = job._answer(key)
            if answer is None or answer[1] != (key[1] in closure[key[0]]):
                raise ArithmeticError("retirement hid an unresolved or wrong answer")
            continue
        visited.append(key)
        result = job.resolve(key)
        decisions.append(result)
        paths = job._paths(key)
        full = [p.done(k) for p, k in zip(paths, job._depths(key), strict=True)]
        if not result[-1]:
            if not any(full):
                raise ArithmeticError("negative had no exhausted endpoint")
            fields["negative_pairs"] += 1
        if full[job.anchor]:
            unlinked.add(t)
            for v in rows:
                if later.get(v, -1) > later[s] and v in paths[job.anchor].arrival:
                    prepaid[v] += 1
                    fields["future_pairs"] += 1
        if full[job.row]:
            closed.add(s)
            fields["forward_pairs"] += sum(u in paths[job.row].arrival for u in columns)
            fields["replaced_pairs"] += prepaid[s]
    fields.update(closed_rows=len(closed), closed_columns=len(unlinked))
    return visited, decisions, fields


def _trial(data, ordinal, sweep, mode, factors, stats, plan, log, trace, *, policy):
    live = policy != "sample"
    linked = policy in ("retire", *WINDOW_CONTROLS)
    ranked = policy in ("double", "prefix", "universal", "dense", "runs", "bits",
                        *rank_dispatch.PACKED)
    rank_fields = {}
    transfer_plan = "restore" if policy == "recover" else policy
    active = ranked or transfer_plan in ("frontier", "pivot", *rent.ADAPTIVE, *transfer.POLICIES)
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
        expected_index = (active or linked or policy == "groups") and not certified
        if log["contact_index_declined"] or (log["contact_index_bytes"] > 0) != expected_index:
            raise ValueError("missing grouping index or unexpected allocation")
    visited = [] if certified else cells
    if active or linked or policy == "groups":
        visited = _exceptions(job, rows, columns, pair)
        prefix["bulk"] = len(cells) - len(visited)
        if (not visited) != certified:
            raise ArithmeticError("inconsistent exception eligibility")
    closure = graph.closure(distinct[0], True, inverse)
    for key in set(cells) - set(visited):
        proof = job._answer(key)
        if proof is None or proof[1] != (key[1] in closure[key[0]]):
            raise ArithmeticError("bulk certificate hides an unresolved or wrong answer")
    if active or linked:
        if transfer_plan in (*rent.ADAPTIVE, *transfer.DELAYED) or (policy in transfer.EAGER and not certified):
            visited, decisions, rank_fields = transfer.replay(job, rows, columns, closure, transfer_plan)
            changes = {}
        elif not active:
            visited, decisions, changes = _retire(job, rows, columns, visited, closure)
        elif certified:
            visited, decisions, changes = [], [], activation_dispatch.fields()
        elif ranked:
            visited, decisions, rank_fields = rank_dispatch.replay(job, rows, columns, closure, policy)
            changes = dict(jump_limited=False)
        else:
            visited, decisions, changes = activation_dispatch.replay(job, rows, columns, closure, policy)
        prefix.update(changes)
        prefix["bulk"] = len(cells) - len(visited)
    else:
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
    fields.update(rank_fields)
    if policy in (*WINDOW_CONTROLS, "recover"):
        size = 256 * (m + n) if policy == "window" else 32 * (m + n) + 128 * min(m, n)
        fields.update(factor_bytes=2560 + size, factor_request=2560 + size)
        _expect(2560 + size, plan["scratch"], "factor plan charge")
        if policy != "sorted":
            opened = sum(v is not None for v in _first(job, job.row).values())
            fields.update(window_bytes=0 if certified else 8 * len(rows), window_declined=False,
                          window_resumed=0 if certified else opened, window_released=0)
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
    policies = ("sample", "live", "groups", "retire", "frontier", "pivot", "double",
                "prefix", "universal", "dense", "runs", "bits", *rank_dispatch.PACKED,
                *rent.ADAPTIVE, *transfer.POLICIES, *WINDOW_CONTROLS, "recover")
    parser.add_argument("--policy", choices=policies, default="sample")
    args = parser.parse_args()
    print(json.dumps(audit(args.private, policy=args.policy), indent=2, sort_keys=True))
