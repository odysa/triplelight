"""Audit the opt-in retirement dispatch of native test fixtures on a 64-bit target."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from .retire_checks import chains, compare
from .traces import _expect
from .walks import Snapshot


def _inputs(case, n):
    if case == "forest":
        graph, left, right = chains(n)
        return graph, [(v, 2) for v, _ in left], [(v, 3) for v, _ in right], 0
    if case == "blocks":
        left = [(i + 10, 1 + i % 5) for i in range(48)]
        right = [(i + 100, 1 + i % 7) for i in range(48)]
        edges = [(v, 1 + i % 3) for i, (v, _) in enumerate(left)]
        for j, (t, _) in enumerate(right):
            group = [2, 1, 2, 0, 2, 3, 1, 3][j // 6]
            if group:
                edges.append((group, t))
        return Snapshot(range(1, 148), edges), left, right, 7753
    if case == "gap_retired":
        left = [(i + 2, 2) for i in range(n)]
        right = [(i + n + 2, 3) for i in range(n)]
        edges = [(s, 1) for s, _ in left[:-1]] + [(n + 1, 2 * n + 2)]
        edges.extend((1, t) for t, _ in right)
        return Snapshot(range(1, 2 * n + 3), edges), left, right, 6 * n * (n - 1)
    if case == "overlap":
        left = [(s, 2) for s in range(1, 128)]
        right = [(1, 3)] + [(t, 3) for t in range(128, 254)]
        edges = [(s, 1) for s, _ in left[1:]] + [(1, t) for t, _ in right[1:]]
        return Snapshot(range(1, 254), edges), left, right, 6 * (127 * 127 - 1)
    if case == "unstarted":
        graph = Snapshot(range(1, 6), [(1, 4), (4, 5), (2, 3)])
        return graph, [(1, 2), (2, 3)], [(3, 5)], 15
    if case == "singleton":
        graph = Snapshot(range(1, 8), [(2, 6), (6, 7), (1, 4), (3, 4), (1, 5)])
        return graph, [(2, 2), (3, 3)], [(4, 5), (5, 7)], 15
    raise ValueError("unknown retirement fixture")


def _prelude(graph, rows, columns, inverse):
    labels = {t: graph.first(int(not inverse), t) for t, _ in columns}
    first = {t: v for t, v in labels.items() if v is not None}
    counts = Counter(first.values())
    stats = Counter(included=0, direct=0, meet=0, single=0)
    matched = len(columns)
    row_edges = 0
    for s, _ in rows[:matched]:
        f = graph.first(int(inverse), s)
        if f is None:
            continue
        row_edges += 1
        direct = counts[s]
        meet = counts[f] if s != f else 0
        single = int(f in first and first[f] not in (s, f))
        if direct + meet + single == len(first):
            stats.update(included=1, direct=direct, meet=meet, single=single)
    groups = len(counts)
    stats.update(groups=groups, events=2 * matched, edges=row_edges + len(first),
                 live_columns=len(first), matched=matched,
                 index_bytes=516 + 28 * groups + 4 * len(columns) + 16 * len(rows))
    return stats


def _trial(case, n, reverse, actual):
    graph, left, right, expected = _inputs(case, n)
    if reverse:
        left, right = right, left
    transpose = len(left) < len(right)
    rows, columns = (right, left) if transpose else (left, right)
    old, result, _ = compare(graph, left, right, inverse=reverse)
    if result.count != expected or result.probes:
        raise ArithmeticError("unexpected independent projection or prelude")
    # These particular tests open both sides once per matching or paired round.
    a = len(left) - (0 if transpose else result.unopened)
    b = len(right) - (result.unopened if transpose else 0)
    checks = dict(strategy="meeting", plus=True, inverse=reverse, predicate_known=True,
                  eligible=True, fallback=False, sources=a, targets=b, pairs=result.explicit,
                  events=result.events, edges=result.edges, seeks=result.events, rounds=result.events // 2,
                  rows=sum(w for _, w in left) * sum(w for _, w in right), contact="meeting",
                  contact_policy="retire", contact_index_declined=False, contact_transposed=transpose,
                  contact_retired=0, contact_reverse_pairs=int(case == "unstarted"),
                  contact_visits=result.anchor_visits, contact_skipped=result.unopened)
    prelude = _prelude(graph, rows, columns, reverse ^ transpose)
    checks.update({"contact_" + k: v for k, v in prelude.items()})
    for field in ("probes", "reserved", "redeemed", "bulk", "unopened", "closed_columns", "closed_rows",
                  "forward_pairs", "future_pairs", "replaced_pairs", "negative_pairs"):
        checks["contact_" + field] = getattr(result, field)
    for key, want in checks.items():
        _expect(want, actual[key], f"{case} {n} {reverse} {key}")
    return dict(case=case, parameter=n, expected_count=expected, grouped_pairs=old.explicit, **checks)


def verify(capture):
    expected = {(label, n, inv) for label, choices in
                (("forest", [2, 7, 64]), ("gap_retired", [8, 64, 32768]),
                 ("overlap", [0]), ("blocks", [0]), ("unstarted", [0]))
                for n in choices for inv in (False, True)}
    expected.add(("singleton", 0, False))
    records = {}
    for line in capture.read_text().splitlines():
        prefix, _, data = line.partition("{")
        match = re.search(r"contact_(\w+)(?: (\d+))?(?: (Row|Column))? $", prefix)
        if not match or not data:
            continue
        log = json.loads("{" + data)
        if log.get("contact_policy") != "retire":
            continue
        name, number, direction = match.groups()
        key = name, int(number or 0), direction == "Column"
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
