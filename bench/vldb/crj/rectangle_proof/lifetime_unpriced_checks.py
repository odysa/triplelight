"""Unpriced switches in a sparse ordered product, with invariant degrees."""
from collections import Counter
from itertools import product
import json

from .lifetime_blocks_checks import _fees
from .lifetime_chains_checks import _need
from .lifetime_scattered import Scattered
from .lifetime_unpriced import order, support


def _run(g, high, c, d, *, mode="wide", free=frozenset(), search=False):
    n = 4*g
    cells = support(g, high, mode=mode)
    hits = len(high-free)
    rows, cols = [-1]*n, [-1]*n
    opened = ended = total = joint = best = 0
    active = set()
    degrees = Counter()
    seen = set()
    for i, j in order(g, high, mode=mode):
        _need((i, j) in cells and i > cols[j] and j > rows[i], "bad order")
        opened += int(rows[i] < 0)+int(cols[j] < 0)
        cols[j], rows[i] = i, j
        degrees[0, i] += 1
        degrees[1, j] += 1
        if j == (i+g) % n and i-g not in free:
            active.add(i)
        total += 1
        best = max(best, (opened-ended)*c+d*len(active))
        joint = max(joint, len(active))
        for s, v, partner in ((0, i, j), (1, j, i)):
            if partner == (n-1 if v < 3*g else 3*g-1):
                ended += 1
                seen.add((s, v))
                root = (v-g) % n if s else v
                if (0, root) in seen and (1, (root+g) % n) in seen:
                    if root-g not in free:
                        active.remove(root)
    _need(total == len(cells) and opened == ended == 2*n and not active, "lost payments")
    _need(best == 6*g*c+(3+hits)*d and joint == hits+3, "unexpected peak")
    if search:
        missing = set(product(range(n), repeat=2))-cells
        fees = (x for x in _fees(n, g, c, d)
                if not (x.rows and x.cols and x.rows[0]-g in free))
        model = Scattered(n, n, missing, fees).prices()
        _need(model.possible(best) and not model.possible(best-1), "budget disagreement")
    return degrees, dict(n=n, c=c, d=d, high=hits, events=total, peak=best, tickets=joint)


def _small():
    stats = Counter()
    for g in range(2, 11):
        same = None
        for choices in product((False, True), repeat=g-2):
            high = {i for i, b in enumerate(choices, 1) if b}
            for c, d in ((1, 2), (2192, 5440)):
                for balanced in (False, True):
                    degrees, result = _run(g, high, c, d, mode="wide" if balanced else "plain",
                                           search=g <= 5)
                    if balanced:
                        if same is None:
                            same = degrees
                        _need(degrees == same, "degree order changed")
                    stats.update(cases=1, budgets=2*int(g <= 5), events=result["events"])
    return stats


def _large():
    g = 8192
    same = None
    for c, d in ((2192, 5440), (1, (4*g)**2)):
        for high in (set(), set(range(1, g-1, 2)), set(range(1, g-1))):
            degrees, result = _run(g, high, c, d)
            if same is None:
                same = degrees
            _need(same == degrees, "large degrees changed")
            yield result


def _choice(values):
    return {2*i+2-int(bit) for i, bit in enumerate(values)}


def _lists(g, high):
    rows = [[] for _ in range(8*g)]
    for i, j in sorted(support(g, high, mode="adjacent")):
        rows[i].append(j)
        rows[4*g+j].append(i)
    return rows


def _verify_reads(g):
    k = (g-2)//2
    plain = _lists(g, _choice([0]*k))
    enabled = _lists(g, _choice([1]*k))
    changes = {}
    for index, row in enumerate(plain):
        for pos, v in enumerate(row):
            if v == enabled[index][pos]:
                continue
            i, j = (index, v) if index < 4*g else (v, index-4*g)
            _need(i in (3*g-1, 3*g) and 2*g < j < 3*g-1, "a priced rank moved")
            changes[index, pos] = (j-2*g-1)//2
    _need(len(changes) == 4*k, "missing switches")
    for bits in product((False, True), repeat=k):
        current = _lists(g, _choice(bits))
        for index, row in enumerate(current):
            _need(len(plain[index]) == len(row), "degree changed")
            for pos, v in enumerate(row):
                bit = changes.get((index, pos))
                expected = enabled if bit is not None and bits[bit] else plain
                _need(v == expected[index][pos], "address depends on another bit")
    return len(changes)


def _adjacent():
    stats = Counter()
    for g in range(4, 15):
        k = (g-2)//2
        stats["variable_addresses"] += _verify_reads(g)
        for bits in product((False, True), repeat=k):
            high = _choice(bits)
            _, result = _run(g, high, 1, 2, mode="adjacent", free=_choice([0]*k),
                             search=g <= 6)
            _need(result["high"] == sum(bits), "wrong population")
            stats.update(cases=1, budgets=2*int(g <= 6), events=result["events"])
    return stats


def _flexible():
    stats = Counter()
    for g in range(2, 7):
        for states in product(range(4), repeat=g-2):
            free = {x for x, y in enumerate(states, 1) if y & 2}
            high = {x for x, y in enumerate(states, 1) if y & 1}
            _, result = _run(g, high, 1, 2, mode="plain", free=free, search=g <= 5)
            stats.update(cases=1, budgets=2*int(g <= 5), events=result["events"])
    return stats


def _scale_adjacent():
    g = 8192
    k = (g-2)//2
    for c, d in ((2192, 5440), (1, (4*g)**2)):
        for bits in ([0]*k, [1]*k):
            _, result = _run(g, _choice(bits), c, d, mode="adjacent", free=_choice([0]*k))
            yield result


if __name__ == "__main__":
    report = dict(small=_small(), adjacent=_adjacent(), flexible=_flexible(),
                  large=list(_large()), rank_scale=list(_scale_adjacent()))
    print(json.dumps(report, sort_keys=True, indent=2))
