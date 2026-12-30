"""Check integral certificates against all observed labeled completions."""
from collections import Counter, defaultdict
from itertools import combinations
from math import comb
import argparse
import json


def require(condition, witness):
    if not condition:
        raise AssertionError(witness)


def families(rows, cols, refine):
    """A direct enumeration with no matrix-realization algorithm."""
    bins = defaultdict(list)
    for bits in range(1 << (rows * cols)):
        occupied = [divmod(k, cols) for k in range(rows * cols) if bits >> k & 1]
        rr = Counter(i for i, j in occupied)
        cc = Counter(j for i, j in occupied)
        r = tuple((rr[i], i % refine) for i in range(rows))
        c = tuple((cc[j], j % refine) for j in range(cols))
        hist = Counter((r[i], c[j]) for i, j in occupied)
        bins[r, c, tuple(sorted(hist.items()))].append(bits)
    return bins


def positions(i, j, k, l, cols):
    return i * cols + j, i * cols + l, k * cols + j, k * cols + l


def rect(i, j, k, l):
    return min(i, k), min(j, l), max(i, k), max(j, l)


def observed(worlds, rows, cols):
    """Exactly which rectangles occur as a difference of completions?"""
    choices = set(worlds)
    edges = set()
    for i, k in combinations(range(rows), 2):
        for j, l in combinations(range(cols), 2):
            nw, ne, sw, se = positions(i, j, k, l, cols)
            base = (1 << nw) | (1 << se)
            flip = base | (1 << ne) | (1 << sw)
            if any((x & flip) == base and (x ^ flip) in choices for x in worlds):
                edges.add((i, j, k, l))
    return edges


def predicted(r, c, hist):
    nr, nc = Counter(r), Counter(c)
    slack = {p: min(h, nr[p[0]] * nc[p[1]] - h) for p, h in hist.items()}
    for i, k in combinations(range(len(r)), 2):
        for j, l in combinations(range(len(c)), 2):
            if r[i] != r[k] and c[j] != c[l]:
                continue
            first = r[i], c[j]
            second = r[k], c[l]
            bound = 2 if first == second else 1
            if min(slack.get(first, 0), slack.get(second, 0)) >= bound:
                yield i, j, k, l


def factors(i, j, k, l, support_r, support_c, edges):
    """Decompose a rectangle into actual trades on this support."""
    if i == k or j == l:
        return ()
    if rect(i, j, k, l) in edges:
        return ((i, j, k, l),)
    for a in support_r:
        if rect(i, j, a, l) in edges and rect(a, j, k, l) in edges:
            return (i, j, a, l), (a, j, k, l)
    for b in support_c:
        if rect(i, j, k, b) in edges and rect(i, b, k, l) in edges:
            return (i, j, k, b), (i, b, k, l)
    raise AssertionError((i, j, k, l, support_r, support_c, edges))


def witness(r, c, a, b, edges, stats):
    cols = len(c)
    d = [((a >> z) & 1) - ((b >> z) & 1) for z in range(len(r) * cols)]
    changes = [(divmod(z, cols), sign) for z, sign in enumerate(d) if sign]
    left = {i for (i, j), sign in changes}
    right = {j for (i, j), sign in changes}
    anchors = {r[i]: (i, j) for (i, j), sign in changes}
    targets = {c[j]: (i, j) for (i, j), sign in changes}
    output = [0] * len(d)
    count = 0
    for (i, j), sign in changes:
        u, p = anchors[r[i]]
        q, v = targets[c[j]]
        for box in [(i, j, u, p), (u, j, q, v)]:
            trades = factors(*box, left, right, edges)
            if len(trades) == 2:
                stats['indirect'] += 1
            for tr in trades:
                nw, ne, sw, se = positions(*tr, cols)
                output[nw] += sign
                output[ne] -= sign
                output[sw] -= sign
                output[se] += sign
                count += 1
    require(output == d and count <= 4 * len(changes), (a, b, output, d))
    stats['trades'] += count
    stats['max_trades'] = max(count, stats['max_trades'])
    stats['pairs'] += 1
    stats['compatible_masks'] += 1 << (len(r) + len(c) - len(left) - len(right))


def audit(rows, cols, refine):
    data = families(rows, cols, refine)
    counts = Counter()
    for (r, c, items), worlds in data.items():
        actual = observed(worlds, rows, cols)
        proposed = set(predicted(r, c, dict(items)))
        require(actual == proposed, (r, c, items, actual, proposed))
        counts['distinct_switches'] += len(actual)
        for a, b in combinations(worlds, 2):
            witness(r, c, a, b, actual, counts)
    expected = sum(comb(len(w), 2) for w in data.values())
    require(counts['pairs'] == expected, counts)
    counts.update(matrices=1 << (rows * cols), families=len(data))
    return dict(counts, rows=rows, cols=cols, split=refine)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--full", action="store_true")
    args = cli.parse_args()
    sizes = [(2, 3, 1), (3, 3, 1), (3, 4, 1)]
    if args.full:
        sizes.extend([(3, 5, 1), (4, 4, 1), (4, 4, 2)])
    for size in sizes:
        print(json.dumps(audit(*size), sort_keys=True), flush=True)
