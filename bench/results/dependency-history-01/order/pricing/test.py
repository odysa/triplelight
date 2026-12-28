"""Executable controls for the retained-prefix price interval."""
from collections import Counter
from itertools import permutations, product
import json

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from clipped import Price, quote, settle
from oracle import actual, corners, restrict, tapes, verify


def adversary(h, position):
    assert 1 <= position <= h
    s, x, y, t, other = 2 * h, 4 * h, 7 * h, 7 * h + 1, 7 * h + 2
    edges = {(s, t), (x, t), (s, y)}
    for i in range(h - 1):
        edges.update([(s, x + 1 + i), (x, 5 * h + 1 + i)])
        edges.update([(h + i, t), (s + 1 + i, t)])
        lo, hi = i, 3 * h + i
        a, b = (lo, hi) if i < position - 1 else (hi, lo)
        edges.update([(a, y), (b, other)])
    assert not {a for a, b in edges} & {b for a, b in edges}
    return edges, [(s, t), (x, t), (s, y)]


def distinguish(h):
    records = {}
    for j in sorted({1, h // 2, h - 1, h}):
        edges, p = adversary(h, j)
        full = tapes(edges, p)
        for mixed in [False, True]:
            proof = corners(full, p, mixed)
            base, initial = actual(p, proof)
            price, target, unseen, extra = verify(p[::-1], full, proof, initial, mixed)
            assert (base, target, price, unseen, extra) == (2 * h, h + j, Price(h, h), j, min(j, h - 1))
            degrees = tuple(Counter(e[d] for e in edges) for d in range(2))
            now = degrees, initial, restrict(full, initial), full
            assert now == records.setdefault(j, now)
    same = records[1]
    t = (1, p[2][1])
    for d, initial, old, hist in records.values():
        assert (d, initial, old) == same[:3]
        assert all(hist[k] == same[3][k] for k in hist if k != t)
    assert records[h][-1][t][:h - 1] == records[h - 1][-1][t][:h - 1]
    assert records[h][-1][t][h - 1] != records[h - 1][-1][t][h - 1]
    return dict(base=2 * h, low=h + 1, high=2 * h, extra=h - 1)


def experiment():
    totals = Counter()
    for n, ticket in [(2, list(product(range(2), repeat=2))),
                      (3, [(0, 1), (0, 2), (2, 1)])]:
        possible = list(product(range(n), repeat=2))
        orders = list(permutations(ticket))
        for code in range(1 << len(possible)):
            edges = [e for i, e in enumerate(possible) if code >> i & 1]
            full = tapes(edges, ticket)
            for mixed in (False, True):
                proof = corners(full, ticket, mixed)
                for p in orders:
                    base, caps = actual(p, proof)
                    for q in orders:
                        q = q[:1] + q + q[-1:]
                        price, target, missing, extra = verify(q, full, proof, caps, mixed)
                        assert target <= 2 * base and base <= 2 * target
                        totals["trials"] += 1
                        totals["complete_inside"] += int(price.solo == 0)
                        totals["price_exact"] += int(price.low == price.high)
                        totals["outside"] += missing
                        totals["needed_for_cost"] += extra
                        totals["worse"] += int(target > base)
                        totals["better"] += int(target < base)
                        totals["two"] += int(target == 2 * base)
                        totals["sharp_lower"] += int(price.low < price.high and price.low == target)
                        totals["sharp_upper"] += int(price.low < price.high and price.high == target)
    return totals


def sensitivity():
    # Every upward-closed proof on depths 0..2 that holds at (2,2).
    boxes = [x for x in product(range(4), repeat=3) if x[0] >= x[1] >= x[2] and x[2] < 3]
    events = [(0, 0), (0, 1), (1, 1)]
    total = affected = starts = 0
    for certs in product(boxes, repeat=3):
        thresholds = dict(zip(events, certs, strict=True))

        def proved(s, t, i, j):
            return j >= thresholds[s, t][i]

        all_caps = dict.fromkeys([(0, 0), (0, 1), (1, 0), (1, 1)], 2)
        for order in (events, [events[1], events[0], events[2]]):
            for key in all_caps:
                lo = dict(all_caps)
                lo[key] = 1
                if not all(proved(s, t, lo[0, s], lo[1, t]) for s, t in events):
                    continue
                before, v = settle(order, lo, proved)
                after, w = settle(order, all_caps, proved)
                assert before.high >= after.high and after.paired >= before.paired
                if v != w:
                    affected += 1
                    assert after.paired > before.paired
                assert (before.high, before.paired) == (after.high, after.paired) or v != w
                total += 1
                for k in lo:
                    a, _ = settle(order, lo, proved, start={k: 1})
                    assert 0 <= before.high - a.high <= 1
                    assert 0 <= before.paired - a.paired <= 1
                    starts += 1
    return dict(cap_changes=total, start_changes=starts, affected=affected)


if __name__ == "__main__":
    assert __debug__
    assert quote([], {}, True) == Price(0, 0)
    try:
        quote([(0, 0)], {(0, 0): [(0, False)], (1, 0): [(0, False)]}, True)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted an incomplete cover")
    print(json.dumps(dict(dag=[distinguish(n) for n in (2, 3, 7, 31, 127)],
                          graphs=experiment(), staircases=sensitivity()), indent=2, sort_keys=True))
