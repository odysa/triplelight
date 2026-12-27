"""Check graph replies and exhaust the four-prefix offline comparator.

The input graphs are independently specified here. No clock internals or
quotes are used. Each position belongs to at most two oriented cursors.
"""

import csv
from collections import deque
from fractions import Fraction
from itertools import product
import json
import math
from pathlib import Path

BASE = Path(__file__).resolve().parent


def fixtures():
    small = {1: (3, 4), 2: (3, 5), 3: (9, 10), 4: (6,), 5: (7,), 8: (6, 7)}
    yield "small", small, (1, 2), (6, 7), False
    split = {1: (6, 7), 2: (6,), 3: (5, 6), 4: (5, 7), 5: (11, 12, 13, 14),
             6: (8,), 7: (9,), 10: (8, 9)}
    delayed = {**split, 3: (5, 15), 4: (5, 16), 15: (6,), 16: (7,)}
    yield "paired", split, (3, 4), (8, 9), False
    yield "meeting", delayed, (3, 4), (8, 9), True
    yield "early", split, (3, 4), (8, 9), True
    positive = {1: (5, 6), 2: (6,), 3: (5, 7), 5: (11, 12, 13, 14), 6: (8,), 10: (8, 14),
                22: (5, 6), **{i: (5,) for i in range(15, 22)}}
    for name in ("positive", "bad-cache"):
        yield name, positive, (22, 3), (8, 14), False


def prefixes(graph, reverse, root):
    edges = [(u, v) for u in graph for v in graph[u]]
    if reverse:
        edges = [(v, u) for u, v in edges]
    seen, keys = set(), set()
    result = [(set(), set(), 0)]
    todo = deque([root])
    while todo:
        u, prev = todo.popleft(), 0
        for value in sorted(v for a, v in edges if a == u) + [0]:
            key = (reverse, u, prev)
            assert key not in keys
            keys.add(key)
            if value:
                if value != root and value not in seen:
                    todo.append(value)
                seen.add(value)
            result.append((seen.copy(), keys.copy(), value))
            prev = value
    return result


def solve(data, rows, report):
    name, graph, sources, targets, meeting = data
    roots = [*sources, *targets]
    paths = [prefixes(graph, i >= 2, root) for i, root in enumerate(roots)]
    end = [len(p) - 1 for p in paths]
    demands = ((0, 2), (1, 3), (0, 3), (1, 2))

    def witness(i, j, a, b):
        left, right = paths[i][a][0], paths[j][b][0]
        if roots[j] in left or roots[i] in right or (meeting and left & right):
            return True
        if a == end[i] or b == end[j]:
            return False
        return None

    # Replay the certified positive and negative answers against independent
    # FIFO prefixes. The intentionally broken policy is checked up to the
    # first false list end and excluded from every competitive comparison.
    lengths = [0] * 4
    bought, saturated = set(), set()
    accepted, cursor, first = [], 0, 0
    for i, j in demands:
        while (answer := witness(i, j, lengths[i], lengths[j])) is None:
            row = rows[cursor]
            cursor += 1
            assert (row["bid"], row["source"], row["target"]) == (cursor, roots[i], roots[j])
            for side, root in enumerate((i, j)):
                bit, tag = 1 << side, "fr"[side]
                key = (side == 1, row[tag + "node"], row[tag + "prev"])
                path, a = paths[root], lengths[root]
                assert path[a + 1][1] - path[a][1] == {key}
                value = row[tag + "value"]
                if not row["move"] & bit:
                    assert value == -1 and not (row["fresh"] | row["saturated"]) & bit
                    continue
                fresh = key not in bought
                assert fresh == bool(row["fresh"] & bit)
                if key in saturated:
                    assert row["ticks"] == 0 and row["saturated"] & bit
                if row["saturated"] & bit:
                    first += int(fresh)
                    saturated.add(key)
                if value != path[a + 1][2]:
                    assert name == "bad-cache" and cursor == 15 and fresh and key in saturated
                    assert (key, value, path[a + 1][2]) == ((False, 5, 13), 0, 14)
                    assert [22, 14] not in report["accepted"] and 14 in paths[0][-1][0]
                    return {"case": name, "invalid_reply": cursor, "expected": 14, "received": 0}
                lengths[root] += 1
                bought.add(key)
        if answer:
            accepted.append([roots[i], roots[j]])
    assert len(rows) == cursor == report["bids"]
    assert accepted == report["accepted"]
    assert (len(bought), sum(lengths), len(saturated), first) == (
        report["reads"], report["events"], report["saturations"], report["first"])

    # Each of four independent cursor prefixes may be empty. Every witness
    # must resolve, with the same rule used by the corresponding online run.
    admitted = 0
    best = [None, None]
    feasible = {(i, j): [[witness(i, j, a, b) is not None for b in range(end[j] + 1)]
                         for a in range(end[i] + 1)] for i, j in demands}
    for x in product(*(range(h + 1) for h in end)):
        if not all(feasible[i, j][x[i]][x[j]] for i, j in demands):
            continue
        admitted += 1
        distinct = len(set.union(*(p[h][1] for p, h in zip(paths, x))))
        for k, bill in enumerate((distinct, sum(x))):
            if best[k] is None or bill < best[k][0]:
                best[k] = (bill, x)
    online = (len(bought), sum(lengths))
    for actual, (optimum, _) in zip(online, best):
        # Check exactly against 1 + sqrt(2) + 1/Q.
        slack = 65536 * (actual - optimum) - optimum
        assert slack <= 0 or slack**2 <= 2 * (65536 * optimum)**2
    return dict(case=name, lengths=end, accepted=accepted, prefixes=lengths, online=online,
                combinations=math.prod(h + 1 for h in end), feasible=admitted, best=best,
                ratios=[str(Fraction(x, y)) for x, (y, _) in zip(online, best)])


def main():
    with (BASE / "saturation.tsv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    report = json.loads((BASE / "saturation.json").read_text(encoding="utf-8"))
    results = []
    for data, record in zip(fixtures(), report["cases"], strict=True):
        assert data[0] == record["name"]
        tape = [{k: int(v) for k, v in row.items() if k not in ("case", "increments")}
                for row in rows if row["case"] == data[0]]
        results.append(solve(data, tape, record))
    assert sum(case.get("combinations", 0) for case in results) == 194976
    assert sum(case.get("feasible", 0) for case in results) == 9242
    print(json.dumps(results, separators=(",", ":")))


if __name__ == "__main__":
    main()
