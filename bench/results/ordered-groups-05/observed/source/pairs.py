"""Finite support certificates for the three interventions and the packed baseline."""

import csv
from collections import Counter, defaultdict
from itertools import groupby, pairwise

import diagnostics
from truth import parse, require


def support(graph, text):
    """Build contiguous goal blocks before choosing physical endpoint order."""
    q = parse(text)
    hidden, left, right, hits, _ = diagnostics.factors(graph, q)
    order = ("g", "a", hidden, "b")
    require(q.keys == tuple(("?" + key, False) for key in order), "order lanes")
    require(q.columns == ("g", "a", "b") and q.limit is None and not q.offset, "unpaged")
    require(min(len(left), len(right)) <= 128 and len(left) != len(right), "single source block")
    require(not left.keys() & right.keys(), "independent endpoint orders")
    words = Counter()
    goals = defaultdict(list)
    for x, ys in hits.items():
        u, n = left[x]
        for y in ys:
            v, m = right[y]
            full = tuple((u | v)[k] for k in order)
            words[full] += n * m
            root, goal = (x, y) if len(left) < len(right) else (y, x)
            goals[goal].append((root, full))
    return words, goals


def group_values(words, lane):
    """Values in each suffix class after the less significant keys have been processed."""
    suffix = defaultdict(set)
    for row in words:
        suffix[row[lane + 1 :]].add(row[lane])
    return [suffix[s] for s in sorted(suffix)]


def forced(words, lane):
    groups = group_values(words, lane)
    return any(max(lo) > min(hi) for lo, hi in pairwise(groups))


def replay(blocks, goals):
    # The examples choose lexical root order. Repeated witnesses have the same
    # full key. Adjacent coalescing preserves every monotonicity decision.
    rows = [row for goal in goals for _, row in sorted(blocks[goal])]
    runs = [k for k, _ in groupby(rows)]
    scattered = 0
    for lane in (3, 2, 1, 0):
        if any(a[lane] > b[lane] for a, b in pairwise(runs)):
            runs.sort(key=lambda r: r[lane])
            scattered += 1
    require(runs == sorted(runs), "stable distribution")
    return scattered


def marginal(words, columns):
    out = Counter()
    for full, n in words.items():
        out[tuple(full[k] for k in columns)] += n
    return out


def certificate(graph, requests, case):
    first, left = support(graph, requests[case + "ok"])
    second, right = support(graph, requests[case + "late"])
    require(len(first) == len(second), "number of distinct complete keys changed")
    require(
        len(first.keys() - second.keys()) == len(second.keys() - first.keys()) == 2, "full-key exchange"
    )
    for projection in ((0,), (1,), (2,), (3,), (0, 1, 3)):
        require(marginal(first, projection) == marginal(second, projection), "weighted marginal")
    require(left.keys() == right.keys(), "active goals")
    for words in (first, second):
        require(forced(words, 0) and forced(words, 1), "mandatory g and a scatters")
    require(forced(second, 2), "late hidden-key scatter")

    def values(groups, g):
        return {row[3] for _, row in groups[g]}

    if case == "fold":
        # Both mixed x blocks contain the same two b values. Pick either one
        # first and its high value precedes the other block's low value.
        mixed = [values(right, g) for g in right if len(values(right, g)) > 1]
        require(len(mixed) == 2 and mixed[0] == mixed[1] and len(mixed[0]) == 2, "forced b scatter")
        possible = {(2, 4), (3, 4), (4, 4)}
        orders = [sorted(left), sorted(left, reverse=True)]
        orders.append(sorted(orders[1], key=lambda g: min(values(left, g))))
    else:
        # Each y has the same b on both sides of the intervention. The initial
        # decision to scatter b therefore agrees in each common dictionary.
        for g in left:
            require(len(values(left, g)) == 1 and values(left, g) == values(right, g), "shared b")
        require(all(len(group) == 1 for group in group_values(first, 2)), "constant h within b")
        require(not forced(first, 2), "legal h is monotone after b")
        possible = {(2, 3), (3, 4)}
        increasing = sorted(left, key=lambda g: (min(values(left, g)), g))
        orders = [increasing, increasing[::-1]]
    reached = {(replay(left, order), replay(right, order)) for order in orders}
    require(reached == possible, "permutation witnesses")
    return possible


def verify(graph, requests):
    return {case: certificate(graph, requests, case) for case in ("ridge", "fold", "dense")}


def compare(folder, predictions):
    """Check only traced F scatters. Full measurement grading belongs to the archive replay."""
    with (folder / "markers.tsv").open(newline="") as source:
        tags = list(csv.DictReader(source, delimiter="\t"))
    markers = {t["marker"]: t for t in tags}
    require(len(markers) == len(tags), "duplicate diagnostic code")
    names = {profile + variant for profile in predictions for variant in ("ok", "late")}
    seen = {}
    with (folder / "calls.tsv").open(newline="") as source:
        for r in csv.DictReader(source, delimiter="\t"):
            if r["phase"] != "diagnostic" or r["arm"] != "F" or r["key"] not in names:
                continue
            item = (r["api"], r["sweep"], r["key"])
            marker = markers[r["marker"]]
            require(item not in seen and marker["route"] == "packed" and r["block"] == "-2", "F trace")
            _, runs, keys, _, varying, passes = map(int, marker["packed"].split(","))
            require(keys == varying == 4 and runs > 0, "four varying keys")
            seen[item] = (runs, passes)
    expect = {(api, s, n) for api in ("ids", "http") for s in ("0", "1") for n in names}
    require(set(seen) == expect, "incomplete F diagnostic matrix")
    result = {}
    for case, possible in predictions.items():
        records = set()
        for api in ("ids", "http"):
            for s in ("0", "1"):
                (n, first), (m, second) = (seen[api, s, case + label] for label in ("ok", "late"))
                require(n == m and (first, second) in possible, "F run or pass counterexample")
                records.add((n, first, second))
        require(len(records) == 1, "observed packed runs or passes varied across API or sweep")
        result[case] = records.pop()
    return result
