"""Exact point separation for the nested one- and two-gap family."""

from collections import Counter, defaultdict
from functools import cache
from itertools import accumulate
from math import lcm

VERTICES = ((2, 0), (0, 2), (2, 2), (2, 1), (2, 3))


def projection(p, paths, side):
    """Return the subset masses and live masks, factoring out deterministic groups."""
    denominator = lcm(*(q.denominator for q, _ in paths))
    size = len(p.batches)
    fixed = [0] * size
    live = [[] for _ in range(size)]
    groups = defaultdict(list)
    for src, dest in p.after.items():
        s, key = p.items[src]
        t = p.items[dest][0]
        col = key % p.w
        if side == "outgoing":
            s, t = size - t, size - s
        group = src if side == "single" else (t, col)
        groups[group].append((src, s, t))
    moving = []
    for group in groups.values():
        assert 1 <= len(group) <= 2
        mass = [0] * (1 << len(group))
        for q, selected in paths:
            mask = sum(1 << i for i, (src, _, _) in enumerate(group) if src in selected)
            mass[mask] += int(denominator * q)
        assert sum(mass) == denominator
        if denominator in mass:
            for i, (_, s, t) in enumerate(group):
                if mass.index(denominator) >> i & 1:
                    fixed[s] += 1
                    if t < size:
                        fixed[t] -= 1
        else:
            moving.append(mass)
            for t in range(size):
                live[t].append(
                    sum(1 << i for i, (_, s, e) in enumerate(group) if s <= t < e)
                )
    labels = [
        (tuple(row), p.slots - load)
        for row, load in zip(live, accumulate(fixed), strict=True)
    ]
    return denominator, moving, labels


def residuals(groups, x, y, a, b, d):
    """Optimize local table shifts. Carry the shared quotient in four states."""
    scores = {0: 0}
    for mass, first, last in zip(groups, x, y, strict=True):
        if first == last == 0:
            continue
        gain = [
            sum(
                n
                * ((a * (j & first).bit_count() + b * (j & last).bit_count() + r) // 4)
                for j, n in enumerate(mass)
            )
            for r in range(4)
        ]
        after = {}
        for rem, prior in scores.items():
            for r, add in enumerate(gain):
                carry, out = divmod(rem + r, 4)
                value = prior + add - d * carry
                if out not in after or after[out] < value:
                    after[out] = value
        scores = after
    return tuple(
        max(v - d * ((r + s) // 4) for s, v in scores.items()) for r in range(4)
    )


def scan(p, paths, side="incoming", candidates=()):
    d, groups, labels = projection(p, paths, side)

    @cache
    def profile(x, y, a, b):
        return residuals(groups, x, y, a, b, d)

    def score(left, right, a, b):
        x, k1 = left
        y, k2 = right
        whole, rem = divmod(a * k1 + b * k2, 4)
        return max(0, profile(x, y, a, b)[rem] - d * whole)

    singles = {label: score(label, label, 2, 0) for label in set(labels)}
    best = max(singles.values())
    seen, pairs = Counter(), Counter()
    for right in labels:
        for left, count in seen.items():
            pairs[left, right] += count
        seen[right] += 1
    total = len(labels) * (len(labels) - 1) // 2
    assert sum(pairs.values()) == total
    positive = stronger = neither = best_pair = 0
    for (left, right), count in pairs.items():
        two = max(score(left, right, a, b) for a, b in VERTICES[2:])
        best_pair = max(best_pair, two)
        positive += count * (two > 0)
        stronger += count * (two > best)
        neither += count * (two > 0 and not (singles[left] or singles[right]))
    positive_gaps = sum(n for label, n in seen.items() if singles[label])
    report = dict(
        pairs=total,
        one=positive_gaps,
        two=positive,
        stronger=stronger,
        neither=neither,
        one_half_maxima=int(2 * best == d),
        two_half_maxima=int(2 * best_pair == d),
    )
    if candidates:
        # The whole-column hull check independently rules out all other pairs.
        found = []
        for u, v in candidates:
            left, right = (
                (labels[u], labels[v])
                if side != "outgoing"
                else (labels[-1 - v], labels[-1 - u])
            )
            values = [score(left, right, a, b) for a, b in VERTICES[2:]]
            if any(values):
                assert values[0] == d // 2
                found.append((u, v))
        assert len(found) == positive
        report["detected"] = found
    return report
