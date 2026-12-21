"""Verify the 64-bit native successor and pivot unit receipts against all cells."""
import argparse
from itertools import product
import json
from pathlib import Path
import re

from .activation import evaluate
from .activation_dispatch import replay
from .activation_shapes import shape
from .contact_traces import _certificate, _prepare
from .probe_traces import _Replay
from .traces import _expect


def _trial(name, n, inverse, policy, log):
    (graph, left, right), _ = shape(name, n)
    if inverse:
        left, right = right, left
    rows = [s for s, _ in left]
    columns = [t for t, _ in right]
    closure = graph.closure(rows, True, inverse)
    if any(not set(columns) <= closure[s] for s in rows):
        raise ArithmeticError("expected a full positive product")

    job = _Replay(graph, inverse, False)
    extras = _prepare(job, rows, columns, lambda s, t: (s, t), True)
    certified, prelude = _certificate(job, rows, columns, lambda s, t: (s, t), True)
    if certified or prelude or any(extras.values()) or len(job.events) != 2 * n:
        raise ArithmeticError("expected a balanced full miss")
    groups = len({graph.first(int(not inverse), t) for t in columns})
    visits, decisions, stats = replay(job, rows, columns, closure, policy)

    trace, prior = [], []
    proof = evaluate(graph, left, right, inverse=inverse, threshold=1, pivots=int(policy == "pivot"),
                     trace=trace, decisions=prior)
    events = [("fr".index(role), root, v, done) for _, _, _, role, root, _, v, done in job.events]
    if (proof.count != n * n or prior != [(s, t, value) for _, s, t, _, value in decisions]
            or trace != events or not all(decision[-1] for decision in decisions)):
        raise ArithmeticError("sparse and exhaustive checks disagree")
    for key in ("group_skips", "direct_skips", "local_hops", "paid", "preclosed", "promotions"):
        _expect(getattr(proof, key), stats[key], "reference " + key)
    _expect(proof.scanned, stats["ordinal_checks"], "reference ordinal checks")

    checks = dict(strategy="meeting", plus=True, inverse=inverse, predicate_known=True,
                  eligible=True, fallback=False, sources=n, targets=n, pairs=len(visits),
                  events=proof.events, edges=proof.edges, seeks=proof.events, rounds=job.rounds,
                  rows=n * n, contact="meeting", contact_policy=policy, contact_index_declined=False,
                  contact_transposed=False, contact_retired=0, contact_reverse_pairs=0,
                  contact_visits=0, contact_skipped=0, contact_unopened=0, contact_events=2 * n,
                  contact_edges=2 * n, contact_matched=n, contact_probes=0, contact_reserved=0,
                  contact_redeemed=0, contact_groups=groups, contact_live_columns=n,
                  contact_included=0, contact_direct=0, contact_meet=0, contact_single=0,
                  contact_bulk=n * n - len(visits))
    checks.update({"contact_" + k: v for k, v in stats.items()})
    for key, want in checks.items():
        _expect(want, log[key], f"{name} {n} {inverse} {policy} {key}")
    return dict(case=name, n=n, expected_count=proof.count, **checks)


def verify(capture):
    families = ("shared", "delayed", "barrier", "private", "split")
    expected = set(product(families, (17, 127), (False, True), ("frontier", "pivot")))
    records = {}
    for line in capture.read_text().splitlines():
        prefix, _, data = line.partition("{")
        match = re.search(r"contact_activation (\w+) (\d+) (Row|Column) $", prefix)
        if not match or not data:
            continue
        log = json.loads("{" + data)
        name, number, direction = match.groups()
        key = name, int(number), direction == "Column", log["contact_policy"]
        if key in records or key not in expected:
            raise ValueError(f"unexpected trial {key}")
        records[key] = _trial(*key, log)
    if records.keys() != expected:
        raise ValueError(f"incomplete unit capture {expected - records.keys()}")
    return [records[key] for key in sorted(records)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    print(json.dumps(verify(parser.parse_args().capture), indent=2, sort_keys=True))
