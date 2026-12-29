"""Predict sparse traversal without linked-list inverses or reused lowlink numbers."""

from bisect import bisect_left
from predict import column

MAX_SLOTS = 65535
SLOT = 14
WIDTH = 64


def hierarchy(n):
    """Total byte length of the 64-way bit hierarchy, including its root word."""
    words = 0
    while n:
        n = (n + 63) // 64
        words += n
        if n == 1:
            break
    return 8 * words


def fixed(n):
    return 2 * hierarchy(n) + 2 * ((n + WIDTH - 1) // WIDTH)


def capacity(n, ids, limit, external=0):
    """Largest stack given simultaneous charges. Zero denotes no room."""
    if not 0 <= n <= 2**31-3 or min(ids, limit, external) < 0:
        raise ValueError("invalid charge")
    return min(n, MAX_SLOTS, max(0, limit - ids - external - fixed(n)) // SLOT)


def sufficient(n, depth, total_positive):
    """Every unresolved vertex outside the path belongs to a cycle with a path vertex."""
    return min(n, depth + max(0, total_positive - 1))


def traverse(rows, limit=None, width=WIDTH):
    """Iterative DFS using absolute discovery timestamps and explicit per-bucket membership.

    The optional limit stops before the first unrepresentable push. On failure no endpoint
    result is returned. Each row is an ascending list of distinct zero-based candidate ranks.
    """
    n = len(rows)
    stamp = [-1] * n
    low = [-1] * n
    opened = [False] * n
    stack, frames, positive = [], [], set()
    buckets = [[] for _ in range((n + width - 1) // width)]
    stats = dict(active_peak=0, depth_peak=0, bucket_peak=0, stack_full=0)
    clock = 0

    def push(v, root):
        nonlocal clock
        if len(stack) == limit:
            stats["stack_full"] = 1
            return False
        stamp[v] = low[v] = clock
        clock += 1
        opened[v] = True
        buckets[v // width].append(v)
        stack.append(v)
        frames.append((v, bisect_left(rows[v], root)))
        stats["active_peak"] = max(stats["active_peak"], len(stack))
        stats["depth_peak"] = max(stats["depth_peak"], len(frames))
        return True

    for root in range(n):
        if stamp[root] >= 0:
            continue
        if not push(root, root):
            return None, stats
        while frames:
            v, offset = frames[-1]
            if offset < len(rows[v]):
                w = rows[v][offset]
                frames[-1] = v, offset+1
                if stamp[w] < 0:
                    if not push(w, root):
                        return None, stats
                elif v == w:
                    positive.add(v)
                elif low[v] != stamp[root]:
                    # The inverse walks newest to oldest. Count more recent
                    # occupants arithmetically. A finalized target costs a full miss.
                    occupants = buckets[w // width]
                    tests = (sum(stamp[u] >= stamp[w] for u in occupants)
                             if opened[w] else len(occupants))
                    stats["bucket_peak"] = max(stats["bucket_peak"], tests)
                    if opened[w]:
                        low[v] = min(low[v], stamp[w])
                continue
            frames.pop()
            if low[v] == stamp[v]:
                cyclic = stack[-1] != v
                while True:
                    member = stack.pop()
                    opened[member] = False
                    if buckets[member // width].pop() != member:
                        raise ValueError("inverse order")
                    if cyclic:
                        positive.add(member)
                    if member == v:
                        break
            if frames:
                parent = frames[-1][0]
                low[parent] = min(low[parent], low[v])
    if stack or clock != n or any(opened) or any(buckets):
        raise ValueError("unfinished traversal")
    if stats["active_peak"] > sufficient(n, stats["depth_peak"], len(positive)):
        raise ValueError("active stack bound")
    return positive, stats


def ranked(ranks, relations, hits):
    """Derive the candidate domain and traversal from parsed triples."""
    sources = {s for relation in relations for s, _ in relation}
    targets = {t for relation in relations for _, t in relation}
    ordered = sorted(sources & targets, key=ranks.__getitem__)
    index = {v: i for i, v in enumerate(ordered)}
    rows = [[] for _ in ordered]
    for relation in relations:
        for s, t in relation:
            if s in index and t in index:
                rows[index[s]].append(index[t])
    for i, row in enumerate(rows):
        rows[i] = sorted(set(row))
    positive, stats = traverse(rows)
    if {ordered[i] for i in positive} != hits:
        raise ValueError("traversal disagrees with Kosaraju")
    return dict(peaks=stats, column=column([ranks[v] for v in ordered]))
