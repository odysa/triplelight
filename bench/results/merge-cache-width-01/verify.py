"""Replay ordered block IDs with physical shard routing and a newest-first memo."""

from collections import deque
from itertools import product
from typing import NamedTuple


class Pass(NamedTuple):
    calls: tuple[int, ...]
    misses: tuple[int, ...]


def simulate(h, capacities, policy, prep, target):
    """Start both tiers cold. Use a single CLOCK hand at the front of each deque."""
    assert policy in {"CLOCK", "FIFO", "LRU"}
    memo = []
    queues = [deque() for _ in capacities]
    marked = set()
    trace = []
    for scan in (prep, target, target, target, target):
        calls, misses = [], []
        for key in scan:
            if key in memo:
                pos = memo.index(key)
                memo[0], memo[pos] = memo[pos], memo[0]
                continue
            calls.append(key)
            memo = [key] + memo[:h - 1]
            shard = key % len(queues)
            queue = queues[shard]
            if key in queue:
                if policy == "LRU":
                    queue.remove(key)
                    queue.append(key)
            else:
                misses.append(key)
                if len(queue) == capacities[shard]:
                    if policy == "CLOCK":
                        while queue[0] in marked:
                            marked.remove(queue[0])
                            queue.rotate(-1)
                    queue.popleft()
                queue.append(key)
            if policy == "CLOCK":
                marked.add(key)
        trace.append(Pass(tuple(calls), tuple(misses)))
    assert trace[0].calls == trace[0].misses == prep
    return trace[1:]


def bounds(h, capacities):
    """One pass, repeated passes and repeated passes with one deletion."""
    k = min(capacities)
    other = sum(capacities) - k
    first = int(other > 0 and h >= k + 2)
    ordinary = min((h + 2) // 4, (h - k + 1) // 3, (other + 2) // 3)
    late = 2 if k == 1 and h >= 5 and other >= 2 else 0
    return first, max(ordinary, late), max(first, late)


def compare(h, capacities, policy, a, f, b):
    """Validate both scores at every pass boundary, including oversized inputs."""
    assert all(tuple(sorted(set(row))) == row for row in (a, f, b))
    assert set(f).union(b) <= set(a)
    old = simulate(h, capacities, policy, a, b)
    new = simulate(h, capacities, policy, f, b)
    first, repeated, single = bounds(h, capacities)
    omitted = len(set(b).difference(f))
    deletions = len(a) - len(f)
    if len(b) <= h:
        assert not any(batch.calls for batch in old[1:])
        assert not new[3].calls
    delta = 0
    combined = []
    for p, (full, filtered) in enumerate(zip(old, new, strict=True), 1):
        delta += len(filtered.misses) - len(full.misses)
        surplus = delta - omitted
        combined.append(delta - deletions)
        assert combined[-1] <= surplus <= (first if p == 1 else repeated)
        if len(b) > h or omitted == 0:
            assert surplus <= 0
        elif omitted == 1:
            assert surplus <= single
        else:
            assert surplus <= omitted // 2 + 1
    return old, new, combined


def ids(capacities, shards):
    """Increasing IDs with a prescribed residue at every preparation position."""
    return tuple(i * len(capacities) + shard for i, shard in enumerate(shards))


def ordinary_family(h, capacities, n, extra=0):
    k = min(capacities)
    small = capacities.index(k)
    z = max(extra, k + 1 - n)
    padding = h - (4 * n - 2 + z)
    assert n > 0 and padding >= 0 and sum(capacities) - k >= 3 * n - 2
    slots = (i for i, c in enumerate(capacities) if i != small for _ in range(c))
    symbols = "Y.H" + "UVY.H" * (n - 1) + "." * (n - 1 + z + padding) + "Z" * z
    a = ids(capacities, (next(slots) if key in "UVH" else small for key in symbols))
    f = tuple(x for x, key in zip(a, symbols, strict=True) if key not in "UVZ")
    b = tuple(x for x, key in zip(a, symbols, strict=True) if key != ".")
    assert len(f) == h + 1 and len(b) == h - padding
    return a, f, b


def exceptional_family(h, capacities):
    small = capacities.index(1)
    slots = [i for i, c in enumerate(capacities) if i != small for _ in range(c)]
    assert h >= 5 and len(slots) >= 2
    a = ids(capacities, slots[:2] + [small] * (h - 1))
    return a, a[:-1], a[:2] + a[-3:]


def short_family(h, capacities, one_deletion):
    """An isolated first target and then only keys in a smallest shard."""
    k = min(capacities)
    small = capacities.index(k)
    other = (small + 1) % len(capacities)
    if one_deletion:
        a = ids(capacities, [other] + [small] * h)
        if k == 1:
            return a, a[:-2] + a[-1:], a[:1] + a[-2:]
        return a, a[:-1], a[:1] + a[-k - 1:-k] + a[-2:]
    a = ids(capacities, [other] + [small] * (h - 2 + k + 1))
    return a, a[:h - 1] + a[-1:], a[:1] + a[-k - 1:]


def test_maxima(policy):
    """Attain all three stated bounds at changes of regime and in between."""
    vectors = [
        (1,), (5,), (1, 1), (2, 1), (1, 1, 1), (1, 3), (1, 4),
        (3, 2), (7, 4, 2), (3, 6, 4, 2), (31, 5),
        (1,) * 16, (2,) * 16, (3,) * 16, (6,) * 16,
    ]
    count = 0
    for capacities in vectors:
        k = min(capacities)
        for h in sorted(set(range(1, 20)) | {20 * k - 3, 20 * k - 2, 20 * k + 2}):
            one, repeated, single = bounds(h, capacities)
            if not one:
                _, _, combined = compare(h, capacities, policy, (1,), (), (1,))
                assert combined == [0] * 4 and repeated == single == 0
                count += 1
                continue
            assert repeated >= single >= one
            a, f, b = short_family(h, capacities, False)
            _, _, combined = compare(h, capacities, policy, a, f, b)
            assert combined == [one] * 4

            if single == 2:
                a, f, b = exceptional_family(h, capacities)
            else:
                a, f, b = short_family(h, capacities, True)
            _, _, combined = compare(h, capacities, policy, a, f, b)
            assert len(a) - len(f) == 1 and combined[1:] == [single] * 3
            count += 2
            if repeated == single == 2:
                continue
            a, f, b = ordinary_family(h, capacities, repeated)
            _, _, combined = compare(h, capacities, policy, a, f, b)
            assert combined[1:] == [repeated] * 3
            count += 1
    return count


def test_families(policy):
    count = 0
    for k in range(1, 6):
        for n in range(1, 5 * k + 2):
            for extra in range(2 if n > k else 1):
                z = max(extra, k + 1 - n)
                width = 4 * n - 2 + z
                for h in (width, width + 7):
                    for caps in ((k,) * 16, (max(k, 3 * n - 2), k)):
                        if sum(caps) - k < 3 * n - 2:
                            continue
                        a, f, b = ordinary_family(h, caps, n, extra)
                        old, new, combined = compare(h, caps, policy, a, f, b)
                        assert [len(p.misses) for p in old] == [n, 0, 0, 0]
                        assert [len(p.misses) for p in new] == [3 * n - 2 + z, n, 0, 0]
                        assert combined == [0, n, n, n]
                        if n > k:
                            assert n == (len(a) - len(f)) // 2 + 1
                        count += 1
    return count


def test_examples(policy):
    a, f, b = ordinary_family(6, (1, 4), 2)
    assert a == (0, 2, 5, 7, 9, 10, 12, 15, 16)
    assert f == (0, 2, 5, 10, 12, 15, 16) and b == (0, 5, 7, 9, 10, 15)
    old, new, combined = compare(6, (1, 4), policy, a, f, b)
    assert old[0].misses == (0, 10) and new[0].misses == (0, 7, 9, 10)
    assert new[1].misses == (0, 10) and combined == [0, 2, 2, 2]
    caps = (1,) * 16
    a, f, b = ordinary_family(18, caps, 5)
    old, new, _ = compare(18, caps, policy, a, f, b)
    assert (len(a), len(f)) == (27, 19)
    assert sum(len(batch.misses) for batch in old) == 5
    assert sum(len(batch.misses) for batch in new) == 18
    for h in range(1, 26):
        a = tuple(range(h + 2))
        if h < 3:
            a, f, b = (1,), (), (1,)
            calls = [(1,)]
        elif h < 5:
            f, b = (0,) + a[2:-1], (1, 2, h + 1)
            calls = [(1, h + 1), (1,)]
        else:
            f, b = a[:2] + a[3:-1], (1, 2, 3, h, h + 1)
            calls = [(2, h + 1), (3,), (1,)]
        _, new, _ = compare(h, (1,), policy, a, f, b)
        assert len(calls) == min(3, (h + 1) // 2)
        assert [p.calls for p in new if p.calls] == calls
        assert all(p.calls == p.misses for p in new)
    return 27


def test_tiny():
    """Exhaust all routings and subsequences of preparations up to length four."""
    count = 0
    for capacities in ((1,), (1, 1), (2, 1)):
        for n in range(1, 5):
            for shards in product(range(len(capacities)), repeat=n):
                a = ids(capacities, shards)
                rows = [tuple(x for i, x in enumerate(a) if mask & (1 << i))
                        for mask in range(1 << n)]
                for h, f, b in product(range(1, 5), rows, rows):
                    compare(h, capacities, "CLOCK", a, f, b)
                    count += 1
    return count


def main():
    print("tiny CLOCK pairs", test_tiny())
    print("policy, bound witnesses, family checks, worked and pass-count examples")
    for policy in ("CLOCK", "FIFO", "LRU"):
        print(policy, test_maxima(policy), test_families(policy), test_examples(policy))
    assert [bounds(8, (k,) * 16)[1] for k in range(1, 9)] == [2, 2, 2, 1, 1, 1, 0, 0]
    print("memo width, (1), (1,1), (1,2), sixteen ones, minimum one")
    for h in (3, 5, 8, 10, 18, 22):
        configs = ((1,), (1, 1), (1, 2), (1,) * 16, (1, h))
        print(h, *(bounds(h, caps)[1] for caps in configs))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    main()
