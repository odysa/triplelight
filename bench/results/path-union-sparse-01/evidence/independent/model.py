"""Exhaustively compare a packed-slot model, absolute DFS timestamps and direct positive walks."""

from itertools import product
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sparse import sufficient, traverse

EMPTY = (1 << 16) - 1
LOOP = 1 << 31


def checked(value):
    if not value:
        raise AssertionError("model invariant failed")


def sparse(rows, limit, width=64):
    """rows represents sorted cursor answers on the already ranked tiny domain."""
    n = len(rows)
    fresh, possible = set(range(n)), set(range(n))
    head = [EMPTY] * ((n + width - 1) // width)
    active, links, frames = [], [], []
    peak, depth, longest = 0, 0, 0

    def result(found):
        return found, dict(active_peak=peak, depth_peak=depth, bucket_peak=longest,
                           stack_full=int(found is None))

    def lookup(y):
        nonlocal longest
        i = head[y // width]
        hops = 0
        while i != EMPTY:
            hops += 1
            longest = max(longest, hops)
            checked(hops <= width and i < len(active))
            if active[i] & ~LOOP == y:
                return i
            i = links[i]
        return None

    def push(x, root):
        nonlocal peak, depth
        i = len(active)
        if i == limit:
            return False
        fresh.remove(x)
        links.append(head[x // width])
        head[x // width] = i
        active.append(x)
        frames.append([i, i, root])
        peak = max(peak, i + 1)
        depth = max(depth, len(frames))
        return True

    for root in range(n):
        if root not in fresh:
            continue
        if not push(root, root):
            return result(None)
        while frames:
            frame = frames[-1]
            i, low, start = frame
            x = active[i] & ~LOOP
            y = next((r for r in rows[x] if r >= start
                      and (low != 0 or r == root or r in fresh)), None)
            if y is None:
                frames.pop()
                if low < i:
                    frames[-1][1] = min(frames[-1][1], low)
                    continue
                if len(active) == i + 1 and not active[i] & LOOP:
                    possible.remove(x)
                while len(active) > i:
                    rank = active.pop() & ~LOOP
                    bucket = rank // width
                    checked(head[bucket] == len(active))
                    head[bucket] = links.pop()
                continue
            frame[2] = y + 1
            if y in fresh:
                if not push(y, root):
                    return result(None)
            elif y == x:
                active[i] |= LOOP
            elif low:
                slot = lookup(y)
                if slot is not None:
                    frame[1] = min(low, slot)

    checked(not (fresh or frames or links or active) and all(i == EMPTY for i in head))
    checked(peak <= depth + len(possible))
    return result(possible)


def oracle(rows):
    # A positive return has a simple cycle of length at most n.
    answers = set()
    for root in range(len(rows)):
        layer = {root}
        for _ in rows:
            layer = {y for x in layer for y in rows[x]}
            if root in layer:
                answers.add(root)
                break
            if not layer:
                break
    return answers


def graph(n, edges):
    return [sorted(set(y for a, y in edges if a == x)) for x in range(n)]


def verify(rows, widths):
    true = oracle(rows)
    for width in widths:
        actual = sparse(rows, len(rows), width)
        expected = traverse(rows, width=width)
        checked(actual == expected and expected[0] == true)
        peak = actual[1]["active_peak"]
        checked(peak <= sufficient(len(rows), actual[1]["depth_peak"], len(true)))
        checked(actual == sparse(rows, peak, width))
        if peak:
            bounded = sparse(rows, peak-1, width)
            checked(bounded == traverse(rows, peak-1, width))
            checked(bounded[0] is None and bounded[1]["stack_full"] == 1)
    return actual[1]


def report():
    total = 0
    for n in range(4):
        pairs = list(product(range(n), repeat=2))
        for mask in range(1 << len(pairs)):
            rows = graph(n, [pair for bit, pair in enumerate(pairs) if mask >> bit & 1])
            verify(rows, (1, 2, 64))
            total += 1
    # A previously returned DFS child stays unresolved until a sibling finds it.
    cross = [[1, 2], [0, 1], [1], [4], [3]]
    checked(verify(cross, (1, 2, 64))["active_peak"] == 3)
    # The first child closes before a sibling probes its rank in the same bucket.
    miss = [[1, 2], [1], [1]]
    checked(verify(miss, (1, 2, 64))["bucket_peak"] == 2)
    star = [list(range(1, 64))] + [[0] for _ in range(63)]
    stats = verify(star, (64,))
    checked(stats == dict(active_peak=64, depth_peak=2, bucket_peak=64, stack_full=0))
    # The last active leaf is acyclic. Every other vertex returns, attaining depth + m - 1.
    tight = [list(range(1, 65))] + [[0] for _ in range(63)] + [[]]
    stats = verify(tight, (64,))
    checked(stats["active_peak"] == stats["depth_peak"] + 64 - 1 == 65)
    chain = [[i+1] for i in range(128)] + [[128]]
    checked(verify(chain, (64,))["depth_peak"] == 129)
    return dict(graphs=total, width_pairs=total*3, targeted=5, star_bucket=64, tight_active=65)


if __name__ == "__main__":
    print(report())
