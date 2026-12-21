"""Compare every positive rank diagnostic and independently certify each omitted cell."""
import argparse
from itertools import product
import json
from pathlib import Path
import re

from .activation import evaluate as layered
from .contact_traces import _prepare
from .probe_traces import _Replay
from .rank_dispatch import directory_bytes, replay, scan
from .retire_units import _inputs
from .rank_shapes import hubs
from .ranked import evaluate
from .traces import _expect


ORDERS = {
    "double": None,
    "prefix": dict(prefix=True),
    "universal": dict(prefix=True, guard="universal"),
    "dense": dict(prefix=True, guard="dense"),
    "runs": dict(guard="dense"),
    "bits": dict(guard="dense"),
}


def _trial(name, n, k, holes, inverse, policy, log):
    (graph, left, right), opt = hubs(n, k, name=name, holes=holes)
    if inverse:
        left, right = right, left
    rows = [s for s, _ in left]
    columns = [t for t, _ in right]
    visits, events, rounds, fields = scan(graph, rows, columns, inverse, policy)
    actual, trace = [], []
    cfg = dict(inverse=inverse, decisions=actual, trace=trace)
    if policy == "double":
        run = layered(graph, left, right, threshold=1, pivots=2, **cfg)
    else:
        run = evaluate(graph, left, right, **ORDERS[policy], **cfg)
        for attr, field in (("assignments", "assignments"), ("cached_new", "cached_new"),
                            ("cached_conflict", "conflicts"), ("cached_order", "order")):
            _expect(getattr(run, attr), fields["rank_" + field], "reference " + field)
    if (run.count != n * n or trace != events or visits != actual or opt is None
            or not opt <= run.events <= 2 * opt):
        raise ArithmeticError(f"ordered event, visit, price or count discrepancy on {name} {policy}")
    for key in ("group_skips", "direct_skips", "paid", "promotions"):
        _expect(getattr(run, key), fields["contact_" + key], "reference " + key)
    checks = dict(strategy="meeting", plus=True, inverse=inverse, predicate_known=True,
                  eligible=True, fallback=False, sources=n, targets=n, pairs=len(visits),
                  events=run.events, edges=run.edges, seeks=run.events, rounds=rounds, rows=n * n,
                  contact="meeting", contact_policy=policy, contact_index_declined=False,
                  contact_transposed=False, contact_retired=0, contact_reverse_pairs=0,
                  contact_visits=0, contact_skipped=0, contact_unopened=0, contact_events=2 * n,
                  contact_edges=2 * n, contact_matched=n, contact_probes=0, contact_reserved=0,
                  contact_redeemed=0, contact_groups=n, contact_live_columns=n, contact_included=0,
                  contact_direct=0, contact_meet=0, contact_single=0, contact_bulk=n * n - len(visits),
                  contact_jump_limited=False, **fields)
    for key, want in checks.items():
        _expect(want, log[key], f"{name} {n} {k} {holes} {inverse} {policy} {key}")
    return dict(case=name, hubs=k, holes=holes, n=n, expected_count=run.count, optimum=opt, **checks)


def _pressure(policy, released, actual):
    n = 64
    graph, left, right, expected_count = _inputs("gap_retired", n)
    rows, columns = [s for s, _ in left], [t for t, _ in right]
    closure = graph.closure(rows, True, False)
    job = _Replay(graph, False, False)
    _prepare(job, rows, columns, lambda s, t: (s, t), True)
    visits, _, costs = replay(job, rows, columns, closure, policy)
    reference = evaluate(graph, left, right, **ORDERS[policy])
    if (reference.count != expected_count or reference.events != len(job.events)
            or len(visits) != reference.explicit or reference.explicit != 1):
        raise ArithmeticError("wrong pressure control")
    if released:
        # All n columns first reach the hub. The next distinct arrival
        # would create a second label and the first posting beyond n.
        costs["rank_released"] = costs["rank_limited"] = True
        costs["rank_labels"] = 1
        costs["rank_postings"] = n
        costs["rank_bytes"] = directory_bytes(n, 1, n, 1)
    checks = dict(eligible=True, fallback=False, rows=n * n * 6, pairs=len(visits),
                  events=reference.events, edges=reference.edges, rounds=job.rounds,
                  contact_bulk=n * n - len(visits), contact_index_declined=False,
                  contact_included=n - 1, contact_meet=n * (n - 1), contact_policy=policy, **costs)
    for key, want in checks.items():
        _expect(want, actual[key], f"pressure {policy} {released} {key}")
    return dict(expected_count=reference.count, observed_peak=actual["peak_bytes"], **checks)


def verify(capture):
    cases = (("split", 2, 0), ("split", 3, 0), ("split", 7, 0), ("split", 33, 0),
             ("interleaved", 3, 0), ("interleaved", 7, 0),
             ("dilute", 3, 1), ("dilute", 3, 7),
             ("trap", 4, 0), ("alternating", 4, 0))
    expected = {(name, 127, k, q, inverse, policy)
                for (name, k, q), inverse, policy in product(cases, (False, True), ORDERS)}
    records, pressure = {}, {}
    for line in capture.read_text().splitlines():
        prefix, _, data = line.partition("{")
        if prefix.endswith("contact_directory 64 ") and data:
            log = json.loads("{" + data)
            key = log["contact_policy"], log["rank_released"]
            if key in pressure:
                raise ValueError(f"duplicate pressure record {key}")
            pressure[key] = _pressure(*key, log)
            continue
        match = re.search(r"contact_rank (\w+) (\d+) (\d+) (\d+) (Row|Column) $", prefix)
        if not match or not data:
            continue
        log = json.loads("{" + data)
        name, size, hubs, holes, direction = match.groups()
        key = name, int(size), int(hubs), int(holes), direction == "Column", log["contact_policy"]
        if key in records or key not in expected:
            raise ValueError(f"unexpected trial {key}")
        records[key] = _trial(*key, log)
    if records.keys() != expected:
        raise ValueError(f"incomplete rank unit capture {expected - records.keys()}")
    if pressure.keys() != set(product(("dense", "runs", "bits"), (False, True))):
        raise ValueError("incomplete pressure trials")
    for policy in ("dense", "runs", "bits"):
        if pressure[policy, True]["observed_peak"] >= pressure[policy, False]["observed_peak"]:
            raise ValueError("release did not fit below the original peak")
    return dict(positive=[records[key] for key in sorted(records)],
                pressure=[pressure[key] for key in sorted(pressure)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    print(json.dumps(verify(parser.parse_args().capture), sort_keys=True))
