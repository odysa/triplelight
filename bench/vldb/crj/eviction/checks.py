"""Reproduce the full finite-model ledger. No benchmark worker or private data."""
import argparse
import gzip
import hashlib
import json
from collections import Counter
from fractions import Fraction
from itertools import combinations_with_replacement, islice, product
from pathlib import Path

from ..oracle.cut import Certificate, minimum
from ..oracle.graph import Graph, offline
from .offline import calendar, dynamic
from .schedule import limits, replay
from .traversal import execute
from .witness import rotating


TARGET = Path("bench/results/crj-eviction")
CASES = {"grid": 6 ** 4, "graph": 512 * 8}
CAPS = (2, 4)
POLICIES = ("flush", "cut", "hybrid", "alternate", "near")
FIELDS = ("served", "refused", "events", "backtracks", "paired", "repairs", "resets", "peak", "clauses")


def require(condition, issue):
    if not condition:
        raise ArithmeticError(issue)


def _grids():
    shapes = []
    for lo, hi in combinations_with_replacement(range(3), 2):
        shapes.append(Certificate.witnesses(2, hi, [(1, lo)]))
    rows = [(0, 0), (1, 1), (0, 1), (1, 0), (0, 0)]
    for four in product(shapes, repeat=4):
        yield rows, dict(zip(rows, four)), None


def _graphs():
    cells = list(product(range(3), repeat=2))
    rows = [(0, 0), (1, 1), (2, 2), (0, 1), (2, 1), (1, 0), (1, 2), (0, 2), (2, 0), (0, 1), (1, 1)]
    for mask in range(512):
        edges = {edge for i, edge in enumerate(cells) if (mask >> i) & 1}
        graph = Graph(range(3), sorted(edges))
        reach = edges.copy()
        for mid in range(3):
            reach |= {(i, j) for i, j in cells if (i, mid) in reach and (mid, j) in reach}
        for inverse, plus in product((False, True), repeat=2):
            truth = [(not plus and s == t) or ((t, s) if inverse else (s, t)) in reach for s, t in rows]
            batch = offline(graph, rows, plus, inverse)
            require([batch.decisions[p] for p in rows] == truth, "offline result differs from closure")
            for meeting, certs in enumerate((batch.one_sided, batch.meeting)):
                cfg = dict(plus=plus, inverse=inverse, meeting=bool(meeting))
                yield rows, certs, (graph, cfg, truth)


def _case(rows, certs, observation, summary):
    static = minimum(certs).cost
    costs = {}
    for h in (1, 2, 4):
        opt = dynamic(rows, certs, h)
        alt = calendar(rows, certs, h)
        require(opt == alt, "dynamic and calendar optima disagree")
        if opt is not None:
            require(opt >= static, "dynamic plan beats the unrestricted optimum")
            if static <= h:
                require(opt == static, "an unrestricted plan fits and was missed")
        costs[h] = opt

    entries = []
    for capacity in CAPS:
        for policy in POLICIES:
            rank, ceiling = limits(capacity, policy)
            stats = replay(rows, certs, capacity, policy)
            if observation is not None:
                graph, cfg, truth = observation
                answers, run = execute(graph, rows, capacity, policy, **cfg)
                require(stats == run, "actual cursor movement differs from predicted work")
                require(answers == (None if stats.refused else truth), "executor and closure disagree")
            require(stats.peak <= capacity, "live record cap exceeded")
            require(stats.clauses <= 2 * (rank + 1), "sparse frontier cap exceeded")
            if policy != "flush":
                require(stats.refused == (costs[capacity] is None), "unexpected feasibility status")
            bucket = summary[f"{policy}{capacity}"]
            bucket["paid"] += stats.events
            bucket["resets"] += stats.resets
            bucket["refused"] += stats.refused
            bucket["complete"] += not stats.refused
            if stats.refused:
                bucket["abandoned"] += stats.events
            else:
                require(costs[capacity] is not None and costs[capacity] <= stats.events, "cost undercut")
            for h, opt in costs.items():
                if h > rank or opt is None:
                    continue
                require(not stats.refused, "refused a request feasible under the comparison cap")
                require(stats.events * (rank - h + 1) <= ceiling * opt, "competitive bound failed")
                if h == rank:
                    bucket["compared"] += 1
                    bucket["compared_cost"] += stats.events
                    bucket["optimum"] += opt
                    if opt:
                        bucket["worst"] = max(bucket["worst"], Fraction(stats.events, opt))
            entries.append([getattr(stats, key) for key in FIELDS])
    return [static, *costs.values(), *entries]


def _tightness():
    unit = Certificate.witnesses(1, 1)
    total = 0
    for capacity in range(1, 13):
        for policy in POLICIES:
            if capacity == 1 and policy == "flush":
                continue
            rank, ceiling = limits(capacity, policy)
            for h in range(1, rank + 1):
                period = sum(1 for _ in rotating(capacity, h, policy, 1))
                rows = list(islice(rotating(capacity, h, policy, 4), 3 * period + 1))
                require(len(set(rows)) == len(rows), "repeated pair on tight stream")
                certs = dict.fromkeys(rows, unit)
                stats = replay(rows, certs, capacity, policy)
                first = 1 if policy == "cut" or capacity == 1 else 2
                require(stats.events == 3 * ceiling + first and stats.resets == 3, "tight stream drift")
                side = int(policy in ("alternate", "near") and (rank - capacity // 2 - 1) % 2)
                require(len({pair[side] for pair in rows}) == 3 * (rank + 1 - h) + h, "carry count")
                graph = Graph({root for pair in rows for root in pair}, [])
                answers, run = execute(graph, rows, capacity, policy)
                require(stats == run and answers == [False] * len(rows), "empty walk drift")
                total += 1
    return total


def run():
    groups = {}
    output = bytearray()
    for family, cases in (("grid", _grids()), ("graph", _graphs())):
        summary = {f"{p}{c}": Counter() for c in CAPS for p in POLICIES}
        count = 0
        for record in cases:
            row = _case(*record, summary)
            output.extend(json.dumps([family, count, *row], separators=(",", ":")).encode() + b"\n")
            count += 1
        require(count == CASES[family], "enumeration incomplete")
        for mode in summary.values():
            mode["worst"] = str(mode["worst"])
        groups[family] = summary

    data = dict(
        comparisons=groups, cases=CASES, tight_streams=_tightness(), fields=FIELDS,
        columns=["family", "number", "static", "opt1", "opt2", "opt4",
                 *(f"{p}{c}" for c in CAPS for p in POLICIES)],
        ledger_sha256=hashlib.sha256(output).hexdigest(),
    )
    return json.dumps(data, indent=2, sort_keys=True) + "\n", output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="fresh directory for the report and compressed ledger")
    args = parser.parse_args()
    summary, raw = run()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "checks.jsonl.gz").write_bytes(gzip.compress(raw, mtime=0))
        (args.output / "checks.json").write_text(summary)
    else:
        require(gzip.decompress((TARGET / "checks.jsonl.gz").read_bytes()) == raw, "ledger changed")
        require((TARGET / "checks.json").read_text() == summary, "report changed")
        print(summary, end="")


if __name__ == "__main__":
    main()
