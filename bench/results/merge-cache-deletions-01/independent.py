"""Direct CLOCK slots and a mirrored memo, separate from the queue simulator."""
from itertools import combinations

from cache import clock, fifo, hierarchy, lru


def memo_access(memo, x):
    # Oldest first, with empty slots padded at the left.
    if x not in memo:
        return memo[1:] + (x,), True
    i = memo.index(x)
    result = list(memo)
    result[i], result[-1] = result[-1], result[i]
    return tuple(result), False


def simulate(width, k, scans):
    memo = (None,) * width
    slots = [[None] * k for _ in range(16)]
    marks = [[False] * k for _ in range(16)]
    hands = [0] * 16
    out = []
    for seq in scans:
        calls, misses = [], []
        for x in seq:
            memo, sent = memo_access(memo, x)
            if not sent:
                continue
            calls.append(x)
            i = x % 16
            if x in slots[i]:
                marks[i][slots[i].index(x)] = True
                continue
            misses.append(x)
            j = hands[i]
            while marks[i][j]:
                marks[i][j] = False
                j = (j + 1) % k
            slots[i][j] = x
            marks[i][j] = True
            hands[i] = (j + 1) % k
        out.append((tuple(calls), tuple(misses)))
    return out


def budget(memo, target):
    """Use nontarget slack from the right, without computing an eviction cut."""
    slack = len(memo) - len(target)
    possible = set(target)
    for x in reversed(memo):
        if x not in target:
            slack -= 1
        elif slack >= 0:
            possible.remove(x)
    return len(possible)


def check_memo():
    count = 0
    for width in range(1, 9):
        for used in range(width + 1):
            memo = (None,) * (width-used) + tuple(range(used))
            for n in range(used + 1):
                for inside in combinations(range(used), n):
                    for outside in range(width - n + 1):
                        target = set(inside).union(range(used, used + outside))
                        before = budget(memo, target)
                        for x in target:
                            after, sent = memo_access(memo, x)
                            assert budget(after, target) + int(sent) <= before
                            count += 1
    print("memo budget transitions", count)


def sharp_examples():
    count = 0
    for h in range(3, 13):
        # Distinct filler IDs. For h=8 these are the exact ranks in the note.
        for k in range(1, h-1):
            t = tuple(16 * i for i in range(1, k + 2))
            start = tuple(range(1, h))
            b = (1,) + t
            for first, wanted in ((start + t, ((1,), ())), (start + t[-1:], (t, t))):
                result = simulate(h, k, (first, b))
                assert result[1] == wanted
                for access in (clock, fifo, lru):
                    assert hierarchy(k, (first, b), width=h, access=access) == result
                count += 1

    # One omission loses two hits on different passes, through capacity six.
    a = (1, 2, 16, 32, 48, 64, 80, 96, 112)
    b = (1, 16, 96, 112)
    for k in range(1, 9):
        for first, expected in ((a, ((), ())), (a[:-1], ((112,), (16,) if k < 7 else ()))):
            result = simulate(8, k, (first, b, b))
            assert (result[1][1], result[2][1]) == expected
            for access in (clock, fifo, lru):
                assert hierarchy(k, (first, b, b), access=access) == result
    print("sharp family preparations", count, "single deletion capacities", 8)

    # Every shard's projections are increasing, but global target order changes.
    a = (0, 16, 32, 33, 48, 64, 80, 96, 112, 128)
    b = (33, 0, 16, 48)
    f = tuple(x for x in a if x != 33)
    assert simulate(8, 7, (a, b))[1][1] == (0, 16)
    assert simulate(8, 7, (f, b))[1][1] == (33, 0, 16, 48)

    # A first-pass one-extra bound need not hold over two passes.
    a = (1, 2, 3, 16, 32, 36, 48, 64, 80, 96, 112, 128)
    b = (1, 2, 3, 16, 36, 96, 112, 128)
    f = tuple(x for x in a if x not in (2, 3, 96, 112))
    for k in range(1, 4):
        assert simulate(8, k, (a, b * 2))[1][1] == (16,)
        assert simulate(8, k, (f, b * 2))[1][1] == (2, 3, 16, 96, 112, 128, 16)
    print("order and repeated-pass counterexamples passed")
