"""Audit simultaneous eager and delayed witness modes on native counterexamples."""
import argparse
from itertools import product
import json
from pathlib import Path
import re

from .owner_shapes import cached, decoy, threshold
from .rent_units import Grid
from .traces import _expect
from .transfer import POLICIES, replay
from .walks import Snapshot


NAMES = ("decoy", "cached", "threshold", "evict")
PLANS = ("retire", "switch", "rent", *POLICIES)
LOW = {108000, 111000, 113000, 114000, 118000, 123000, 128000, 132000, 137000, 142000, 147000}


def fixture(name, n):
    answer = n * n
    if name == "threshold":
        graph, a, b = threshold(n)
        price = 47 * (n // 6)
        answer = 2 * n * n // 3
    elif name == "evict":
        a, b = list(range(5 * n, 6 * n)), list(range(6 * n, 7 * n))
        edges = []
        for i, (s, t) in enumerate(zip(a, b, strict=True)):
            x, y = 3 * n + i, 4 * n + i
            edges.extend(((s, x), (x, 2 if i else 1), (1, y), (y, t)))
            if i:
                edges.append((2, y))
        graph = Snapshot(range(1, 7 * n), edges)
        answer, price = n * n - n + 1, 7 * n + 5
    else:
        graph, a, b, price = (decoy if name == "decoy" else cached)(n)
    return graph, dict.fromkeys(a, 1), dict.fromkeys(b, 1), answer, price


def _opening(grid, n, log):
    # This cap admitted one more source but failed to open its target.
    # The complete control supplies the independent matched prefix.
    end = log["events"]
    tape = grid.tape[:end]
    k = end // 2
    if not 0 < end == 2 * k < 2 * n or any(e[6] is None for e in tape):
        raise ArithmeticError("invalid matched-only prefix")
    common = dict(v=1, strategy="meeting", eligible=True, reason="capacity", rows=n * n,
                  sources=k + 1, targets=k, pairs=0, plus=True, inverse=False, predicate_known=True,
                  events=end, edges=end, seeks=end, rounds=k, fallback=True, contact="refused",
                  contact_policy="restore", rent_state="prelude", contact_matched=k, contact_groups=k,
                  contact_live_columns=k, contact_events=end, contact_edges=end,
                  contact_transposed=False, contact_index_declined=False, history_limited=False)
    for prefix, keys in {
        "rent": "upper axes rows calls events remaining request refund",
        "history": "bytes nominations retired promotions assignments",
        "contact": ("closed_rows closed_columns negative_pairs future_pairs replaced_pairs "
                    "forward_pairs index_bytes visits retired unopened reverse_pairs probes "
                    "reserved redeemed included skipped direct meet single bulk"),
    }.items():
        common.update({prefix + "_" + field: 0 for field in keys.split()})
    return common, None


def _check(grid, name, n, log, cap=None):
    policy = log["contact_policy"]
    limits = {}
    if cap is not None:
        if log["peak_bytes"] > cap:
            raise ArithmeticError("reported peak exceeds cap")
        origin = log.get("history_released_at")
        if log.get("history_limited") and origin is None:
            if log["history_bytes"]:
                raise ValueError("unmodeled partial ledger installation")
            origin = -1
        limits = dict(rank_stop=log.get("rank_limited_at"), release=log.get("rank_released_calls"),
                      release_at=log.get("rank_released_after"), history_limit=origin,
                      denied=log["rent_state"] == "denied", declined=log["contact_index_declined"],
                      refusal=log["events"] if log["fallback"] else None)
    if cap == 108000:
        expected, packing = _opening(grid, n, log)
    else:
        expected, packing = grid.measure(policy, **limits)
    for field, value in expected.items():
        _expect(value, log[field], f"{name} {n} {grid.inverse} {cap} {policy} {field}")
    for field in log:
        if field.startswith(("history_", "rank_", "mask_", "rent_", "contact_")):
            if field not in expected and not field.endswith("_ns"):
                raise ValueError(f"untested native counter {field}")
    return dict(name=name, n=n, capacity=cap, reference_count=grid.count,
                optimum=grid.optimum, packing=packing, observed_peak=log["peak_bytes"], **expected)


def verify(log, *, early=False):
    matrix, pressure = {}, {}
    for line in log.read_text().splitlines():
        before, _, encoded = line.partition("{")
        normal = re.search(r"contact_transfer (\w+) (\d+) (Row|Column) $", before)
        special = re.search(r"contact_transfer_pressure threshold 132 (\d+) $", before)
        if normal or special:
            record = json.loads("{" + encoded)
            if normal:
                name, n, order = normal.groups()
                group = matrix.setdefault((name, int(n), order == "Column"), {})
                label = record["contact_policy"]
            else:
                label, group = int(special[1]), pressure
                if record["contact_policy"] != "restore":
                    raise ValueError("wrong pressure control")
            if label in group:
                raise ValueError("duplicate receipt")
            group[label] = record
    if matrix.keys() != set(product(NAMES, (12, 132, 156, 192), (False, True))):
        raise ValueError("incomplete transfer matrix")
    results = []
    for (name, n, inverse), controls in sorted(matrix.items()):
        if controls.keys() != set(PLANS):
            raise ValueError("incomplete plan set")
        grid = Grid(name, n, inverse, make=fixture, execute=replay)
        results.extend(_check(grid, name, n, controls[p]) for p in PLANS)
        if (name, n, inverse) == ("threshold", 132, False):
            base, peak = (controls[k]["peak_bytes"] for k in ("retire", "restore"))
            required = {base - 1, base, base + 20 * n, (base + peak) // 2, peak - 1, peak}
            if not early:
                required.update(LOW)
            if pressure.keys() != required:
                raise ValueError("missing transfer pressure attempts")
            results.extend(_check(grid, name, n, raw, cap) for cap, raw in sorted(pressure.items()))
    return [r for r in results if r["capacity"] is not None] if early else results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--early", action="store_true", help="audit the earlier six-cap panel")
    args = parser.parse_args()
    print(json.dumps(verify(args.capture, early=args.early), sort_keys=True))
