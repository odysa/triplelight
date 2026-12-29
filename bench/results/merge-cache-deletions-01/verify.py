"""Small finite checks of deletion, CLOCK, and the serial two-tier example."""
from argparse import ArgumentParser
from collections import Counter
from itertools import combinations, product
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cache import clock, eviction_order, fifo, hierarchy, lru, scan, vulnerable
from independent import check_memo, sharp_examples, simulate


def subsets(seq):
    return [s for i in range(len(seq) + 1) for s in combinations(seq, i)]


def check_states(extended):
    """Canonical full and partial hand orders, every bit pattern and target overlap."""
    states = domains = transitions = 0
    for k in range(1, 7 if extended else 6):
        for used in range(k + 1):
            for marks in product((0, 1), repeat=used):
                q = tuple(enumerate(marks))
                order = eviction_order(k, q)
                states += 1
                for block in range(used + 1):
                    next_q, lost = clock(k, q, block)
                    after = eviction_order(k, next_q)
                    assert lost == (block == used)
                    if lost:
                        assert after == order[1:] + (block,)
                    else:
                        assert after.index(block) >= order.index(block)
                        assert [x for x in after if x != block] == [x for x in order if x != block]

                for inside in subsets(range(used)):
                    for outside in range(k - len(inside) + 1):
                        target = set(inside).union(range(used, used + outside))
                        worst = vulnerable(k, q, target)
                        remaining = tuple(sorted(target.difference(worst)))
                        end, misses = scan(k, q, worst + remaining)
                        assert misses == worst
                        assert not vulnerable(k, end, target)
                        domains += 1
                        for x in target:
                            next_q, lost = clock(k, q, x)
                            later = set(vulnerable(k, next_q, target))
                            assert not lost or x in worst
                            assert later <= set(worst) - ({x} if lost else set())
                            transitions += 1
    print("CLOCK queues, target domains, transitions", states, domains, transitions)


def lru_misses(k, first, target):
    return tuple(x for j, x in enumerate(target)
                 if x not in first or sum(y > x for y in first) + j >= k)


def ordered(extended):
    count = fit = over = 0
    for n in range(7 if extended else 6):
        full = tuple(range(n))
        choices = subsets(full)
        for k in range(1, n + 2):
            q0, misses = scan(k, (), full)
            assert misses == full
            for target in choices:
                m = len(target)
                base = lru_misses(k, full, target)
                assert base == target[:len(base)]
                assert scan(k, q0, target)[1] == base
                assert scan(k, q0, target * 3)[1] == (target * 3 if m > k else base)
                hits = set(target).difference(base)
                if m <= k:
                    assert set(vulnerable(k, q0, set(target))) == set(base)
                for retained in choices:
                    removed = set(full).difference(retained)
                    lr = lru_misses(k, retained, target)
                    assert scan(k, retained[-k:], target, lru)[1] == lr
                    assert set(lr).difference(base) == hits & removed
                    q, cold = scan(k, (), retained)
                    assert cold == retained
                    after, first = scan(k, q, target)
                    # A virgin hit cannot move closer to eviction by more than
                    # one slot per preceding reference, even on a CLOCK hit.
                    assert set(first) <= set(lr)
                    later = scan(k, after, target * 2)[1]
                    assert len(first) - len(base) <= len(removed & hits)
                    if m <= k:
                        risk = set(vulnerable(k, q, set(target)))
                        assert risk <= set(base) | (removed & hits)
                        assert set(first + later) <= risk
                        assert len(first + later) == len(set(first + later))
                        assert len(first + later) <= len(base) + len(removed & hits)
                        fit += 1
                    else:
                        assert not hits
                        over += 1
                    # One positive fixed weight vector. The set inclusions
                    # and per-page charges imply this for any such vector.
                    def cost(items):
                        return sum(1 + x*x for x in items)
                    assert cost(retained + first + later) <= cost(full + base * (3 if m > k else 1))
                    count += 1
    print("ordered cases, fitting, oversized", count, fit, over)


def lru_futures():
    """Changing queries and repeated IDs. No restriction on target containment."""
    count = 0
    for k in (1, 2, 3):
        full = (0, 1, 2)
        for warm in ((), (1, 2, 0), (3, 2, 1)):
            state = scan(k, (), warm, lru)[0]
            a = scan(k, state, full, lru)[0]
            for keep in subsets(full):
                f = scan(k, state, keep, lru)[0]
                for future in product(range(4), repeat=4):
                    qa, qf = a, f
                    seen = set()
                    for x in future:
                        qa, ma = lru(k, qa, x)
                        qf, mf = lru(k, qf, x)
                        if mf and not ma:
                            assert x in full and x not in keep and x not in seen
                        if x in seen:
                            assert ma == mf
                        seen.add(x)
                    count += 1
    print("LRU common futures", count)


def examples():
    for k in range(1, 13):
        target = tuple(range(k))
        for access in (clock, fifo, lru):
            def calls(first, later):
                return scan(k, scan(k, (), first, access)[0], later, access)[1]
            # Omitting d warm-up reads loses d hits, or one omission saves k.
            for d in range(k + 1):
                assert calls(target[d:], target) == target[:d]
            assert calls(target + (k,), target) == target
            assert calls(target, target) == ()
        if k < 2:
            continue
        # A target outside A breaks containment.
        a = (0,) + tuple(range(2, k + 1))
        b = tuple(range(k + 1))
        assert scan(k, scan(k, (), a)[0], b)[1] == (1,)
        assert scan(k, scan(k, (), a[1:])[0], b)[1] == b

        # Reachable warm queue. A single omission loses k target hits.
        a = tuple(range(1, k + 1))
        q = scan(k, (), (k + 1,) + a[1:] + (0,))[0]
        assert q == tuple((x, 0) for x in a[1:]) + ((0, 1),)
        assert scan(k, q, a + a)[1] == a
        assert scan(k, q, a[1:] + a)[1] == a
        assert scan(k, q, a[1:])[1] == ()

    # A warm omission can save no miss while losing a future hit.
    for k, access, initial, z in ((2, lru, (1, 2), 3), (3, clock, (8, 1, 2, 3), 4)):
        q = scan(k, (), initial, access)[0]
        assert scan(k, q, (1, z, 1), access)[1] == (z,)
        assert scan(k, q, (z, 1), access)[1] == (z, 1)

    # Warm and ordered, all calls in B drawn from A.
    q = scan(3, (), (9, 2, 0, 3, 2))[0]
    assert q == ((2, 1), (0, 0), (3, 1))
    a = (1, 2, 3, 4)
    for first, early, later in ((a, (1, 4), (3,)), (a[1:], (4,), a)):
        q1, paid = scan(3, q, first)
        assert paid == early and scan(3, q1, a)[1] == later

    # Cold, contained changing requests. Compare the same unbounded suffix.
    full, kept, b = (1, 2, 3, 4), (1, 2, 4), (1, 2, 3)
    for first, primer, pair in ((full, (2,), (1, 3, 2)), (kept, (), b * 2)):
        q, lost = scan(2, (), first + (2,))
        assert lost == first + primer
        q, paid = scan(2, q, b * 2)
        assert paid == pair and scan(2, q, b * 2) == (q, pair)

    # In a fitting scan a deferred loss can arrive on the repeat.
    a = (1, 2, 3)
    for first, expected in ((a, ((1,), ())), (a[:2], ((3,), (1,)))):
        q = scan(2, (), first)[0]
        for wanted in expected:
            q, actual = scan(2, q, (1, 3))
            assert actual == wanted
    print("sharp examples and counterexamples passed")


def memo_example():
    a = (1, 2, 16, 32, 48, 64, 80, 96, 112)
    f = a[:2] + a[3:]
    b = (1, 16, 112)
    assert hierarchy(1, (a, b)) == [(a, a), ((1,), ())]
    assert hierarchy(1, (f, b)) == [(f, f), ((16, 112), (16, 112))]
    for first in (a, f):
        assert hierarchy(1, (first, b), memoize=False) == [
            (first, first), (b, (16, 112))
        ]
    # Two omissions, three additional shared misses even with four slots.
    a = (1, 2, 3, 16, 32, 48, 64, 68, 69, 80)
    b = a[:7] + (80,)
    f = a[:1] + a[3:]
    for k in range(1, 5):
        assert hierarchy(k, (a, b))[1][1] == (16, 32, 48, 64)
        assert hierarchy(k, (f, b))[1][1] == (2, 3, 16, 32, 48, 64, 80)
    print("serial eight-entry memo with sixteen one-block CLOCK shards")
    print("baseline shared misses 9 + 0, filtered shared misses 8 + 2")


def layouts(extended):
    for n in range(1, 5 if extended else 4):
        for labels in product((0, 1), repeat=n):
            # Two shard IDs. Spacing preserves the requested order.
            a = tuple(16*i + label for i, label in enumerate(labels))
            masks = subsets(a)
            for width, k in product((1, 2, 3, 4), (1, 2, 3)):
                yield a, masks, masks, width, k
    for a in ((1, 2, 16, 32, 48, 64, 80, 96, 112),
              tuple(range(1, 10)), tuple(range(0, 144, 16))):
        choices = [a[:i] + a[i+1:] for i in range(len(a))]
        for k in (1, 2, 7, 8):
            yield a, subsets(a)[::1 if extended else 17], choices, 8, k


def check_two_tiers(extended):
    cases = bounded = ranks = 0
    for a, masks, choices, width, k in layouts(extended):
        for b in masks:
            ids = set(b)
            repeat = k >= width - 1 or len(b) > width
            for access in (clock, fifo, lru):
                base, lost = hierarchy(k, (a, b), width=width, access=access)[1]
                assert base == b[:len(base)]
                assert len(base) == len(lru_misses(width, a, b))
                if repeat:
                    _, later = hierarchy(k, (a, b * 3), width=width, access=access)[1]
                for f in choices:
                    cases += 1
                    removed = ids.difference(f)
                    new, paid = hierarchy(k, (f, b), width=width, access=access)[1]
                    bonus = set(paid) - set(lost) - removed
                    if bonus:
                        assert bonus == {f[-1]} and f[-1] not in base
                        assert b[0] not in new and k < width - 1
                        assert k == 1 or len(a) - len(f) > 1
                    assert len(paid) - len(lost) <= len(removed) + 1
                    if repeat:
                        bounded += 1
                        _, future = hierarchy(k, (f, b * 3), width=width, access=access)[1]
                        allowed = Counter(later) + Counter(removed.difference(lost))
                        assert not (Counter(future) - allowed)
                        if len(b) <= width:
                            prefix = len(base)
                            cap = prefix + len(removed.difference(base))
                            traffic = b + b[::-1] + b[::2] + b[1::2]
                            visits, extra = hierarchy(k, (f, traffic), width=width, access=access)[1]
                            assert len(visits) <= cap and len(extra) == len(set(extra))
                            assert set(extra) <= set(lost) | removed
                            for j, y in enumerate(b[prefix:], prefix):
                                if y not in f:
                                    continue
                                ranks += 1
                                after = sum(x > y and x % 16 == y % 16 for x in f)
                                assert k - after >= j + len(removed.intersection(b[j+1:])) >= cap
                    if access is clock and len(a) <= 3:
                        assert simulate(width, k, (f, b))[1] == (new, paid)
    print("two-tier cases, bounded repeats, suffix ranks", cases, bounded, ranks)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--extended", action="store_true")
    extended = parser.parse_args().extended
    check_states(extended)
    ordered(extended)
    lru_futures()
    examples()
    check_memo()
    check_two_tiers(extended)
    sharp_examples()
    memo_example()
    print("all checks passed")
