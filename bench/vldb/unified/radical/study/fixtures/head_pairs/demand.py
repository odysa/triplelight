"""Create post-training 17×17 requests without looking at traversal results."""

from collections import Counter, defaultdict, deque
from hashlib import sha256
from heapq import nsmallest
import struct


LANES = ("new-roots", "new-predicate")


def rows(path):
    prior = None
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(24 * 65536), b""):
            for t in struct.iter_unpack("<QQQ", block):
                if prior is not None and prior >= t:
                    raise ValueError("expected strict SPO")
                prior = t
                yield t


def terms(packet):
    return {key for axis in ("left", "right") for key, _ in packet[axis]}


def choose(path, previous):
    """Largest eligible population excluding the old predicate. Low ID wins."""
    forbidden = terms(previous)
    p = previous["predicate"]
    legal = Counter()
    n = 0
    for s, q, o in rows(path):
        n += 1
        if s not in forbidden and o not in forbidden:
            legal[q] += 1
    if n != previous["rows"]:
        raise ValueError("wrong input count")
    q = min((k for k in legal if k != p), default=None, key=lambda k: (-legal[k], k))
    return [(k, legal[k]) for k in (p, q)]


def anchors(path, previous, name, lane, p):
    """Both endpoint IDs are absent from both previous axes."""
    blocked = terms(previous)
    salt = f"head-transfer-v1/{name}/{lane}/".encode("ascii")

    def score(row):
        return sha256(salt + struct.pack("<QQQ", *row)).digest(), row

    def eligible():
        for s, q, o in rows(path):
            if q == p and s not in blocked and o not in blocked:
                yield s, q, o

    return nsmallest(16, eligible(), key=score)


def axes(selected):
    if len(selected) != 16 or len(set(map(tuple, selected))) != 16:
        raise ValueError("need sixteen distinct triples")
    left = [[s, 1 + i % 3] for i, (s, _, _) in enumerate(selected)]
    right = [[o, 1 + i % 5] for i, (_, _, o) in enumerate(selected)]
    return sorted(left + [left[0]]), sorted(right + [right[0]])


def reverse(adj, root, left):
    """Record a positive return independently of the seed visit."""
    length = {}
    expanded = {root}
    queue = deque([(root, 0)])
    while queue:
        t, d = queue.popleft()
        for s in adj.get(t, ()):
            length.setdefault(s, d + 1)
            if s not in expanded:
                expanded.add(s)
                queue.append((s, d + 1))
    return [length.get(s, 0) for s, _ in left]


def packet(path, selected):
    left, right = axes(selected)
    p = selected[0][1]
    adj = defaultdict(list)
    n = edges = 0
    for s, q, o in rows(path):
        n += 1
        if q == p:
            adj[o].append(s)
            edges += 1
    by_target = {t: reverse(adj, t, left) for t in sorted({x for x, _ in right})}
    distance = [[by_target[t][i] for t, _ in right] for i in range(len(left))]
    positive = [
        a * b
        for i, (_, a) in enumerate(left)
        for j, (_, b) in enumerate(right)
        if distance[i][j]
    ]
    return dict(
        schema="ordered-positive-17-v1",
        rows=n,
        predicate=p,
        predicate_edges=edges,
        outer="left",
        left=left,
        right=right,
        distance=distance,
        pairs=len(positive),
        positive=sum(positive),
    )
