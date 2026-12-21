"""Closed-form event tapes, without a graph traversal or native planner."""

from functools import cache
from hashlib import sha256
from struct import pack


class Receipts:
    def __init__(self):
        self.paid = sha256()
        self.combined = sha256()
        self.round = 0
        self.count = 0

    def cell(self, pair):
        self.combined.update(pack("<BQQ", 0, *pair))

    def verdict(self, label):
        encoded = label.encode()
        self.combined.update(bytes((2, int(label != "exhaust"), len(encoded))) + encoded)

    def event(self, pair, reverse, k, y, done=False):
        self.paid.update(pack("<BBBQQQQQ", 3, reverse, done, *pair, self.round, k, y))
        self.combined.update(pack("<BBBQQQ", 1, reverse, done, self.round, k, y))
        self.count += 1

    def digests(self):
        return self.paid.hexdigest(), self.combined.hexdigest(), self.count


@cache
def chains(n, d, column, cut=None):
    """Unreachable opposite endpoints. The active roster is a shrinking diagonal."""
    r = Receipts()
    pairs = []
    for i in range(n):
        s = 1 + i * (d + 1)
        t = s + n * (d + 1)
        pair = (t, s) if column else (s, t)
        pairs.append(pair)
        r.round += 1
        r.event(pair, False, 1, pair[0] + 1)
        r.event(pair, True, 1, pair[1] + 1)
    for pair in pairs:
        r.cell(pair)
        for k in range(2, 2 * d + 2):
            r.round += 1
            done = k == 2 * d + 1
            for reverse in (True, False):
                y = pair[int(reverse)] + (k + 1) // 2 if k % 2 and not done else 0
                r.event(pair, reverse, k, y, done)
                if r.count == cut:
                    return r.digests()
        r.verdict("exhaust")
    return r.digests()


@cache
def clique(n, saturate):
    """All reverse frontiers discover the ordinary rows before touching D_last."""
    r = Receipts()
    for i in range(n):
        pair = i + 1, 2 * n + i + 1
        r.round += 1
        r.event(pair, False, 1, n + 1 if i == 0 else 2 * n + 1)
        r.event(pair, True, 1, 2)
    forward = 1
    for t in range(2 * n + 1, 3 * n + 1):
        pair = (1, t)
        r.cell(pair)
        for k in range(2, n + 1):
            r.round += 1
            r.event(pair, True, k, k + 1 if k < n else 2 * n)
            forward += 1
            pos = forward % (n + 1)
            r.event(pair, False, forward, n + pos if pos else 0)
        r.verdict("meet")
    if not saturate:
        for i in range(3, n + 1):
            for t in range(2 * n + 2, 3 * n + 1):
                r.cell((i, t))
                r.verdict("reverse")
    return r.digests()


def fixture(kind, n, depth, column):
    """Only tiny non-diagonal cases use a materialized in-memory graph."""
    if kind == "saturated":
        terms = range(1, n + 1)
        left = list(terms)
        right = [2 * n + i for i in terms]
        clique = [n + i for i in terms]
        edges = [(1, d) for d in clique]
        edges.extend((a, b) for a in clique for b in clique)
        edges.extend((s, t) for s in left[1:] + [2 * n] for t in right)
    elif kind == "cycles":
        width = n * depth
        edges = [
            (s + 1, (s + step) % width + 1) for s in range(width) for step in (n, 3 * n, 7 * n)
        ]
        left = list(range(1, 61))
        right = list(range(36, 96))
    else:
        raise ValueError("missing family")
    if column:
        return right, left, [(v, u) for u, v in edges]
    return left, right, edges


class Tape:
    def __init__(self, root, graph):
        self.root = root
        self.discovered = set()
        self.first = None
        self.exhausted = False
        self.k = 0
        self.events = self.bfs(graph)

    def bfs(self, graph):
        from collections import deque

        queue = deque((self.root,))
        while queue:
            for y in graph.get(queue.popleft(), ()):
                if y not in self.discovered:
                    self.discovered.add(y)
                    if y != self.root:
                        queue.append(y)
                yield y
            self.exhausted = not queue
            yield 0

    def advance(self, receipt, pair, reverse):
        self.k += 1
        y = next(self.events)
        if self.k == 1:
            self.first = y
        receipt.event(pair, reverse, self.k, y, self.exhausted)


def prove(row, column):
    if column.root in row.discovered:
        return "forward"
    if row.root in column.discovered:
        return "reverse"
    if row.exhausted or column.exhausted:
        return "exhaust"
    if not row.discovered.isdisjoint(column.discovered):
        return "meet"
    return None


@cache
def replay(kind, n, depth, column, saturate):
    from collections import defaultdict

    left, right, edges = fixture(kind, n, depth, column)
    fwd, rev = defaultdict(list), defaultdict(list)
    for u, v in sorted(edges):
        fwd[u].append(v)
        rev[v].append(u)
    rows = [Tape(s, fwd) for s in left]
    columns = [Tape(t, rev) for t in right]
    grouped = defaultdict(list)
    r = Receipts()
    for row, col in zip(rows, columns, strict=True):
        pair = row.root, col.root
        r.round += 1
        row.advance(r, pair, False)
        col.advance(r, pair, True)
        grouped[col.first].append(col)
    closed = set()
    for i, row in enumerate(rows):
        for label, block in grouped.items():
            if label in (row.first, row.root) or row.exhausted:
                continue
            for col in block:
                if col.root in closed or col.root == row.first:
                    continue
                pair = row.root, col.root
                r.cell(pair)
                while not (verdict := prove(row, col)):
                    r.round += 1
                    col.advance(r, pair, True)
                    row.advance(r, pair, False)
                r.verdict(verdict)
                if col.exhausted or (
                    saturate
                    and i + 1 < len(rows)
                    and all(key in col.discovered for key in left[i + 1 :])
                ):
                    closed.add(col.root)
                if row.exhausted:
                    break
    return r.digests()


@cache
def opening(n, denied):
    """One unprobed row, one paid empty end, and one nonempty negative role."""
    r = Receipts()
    first = n + 4
    for i in range(n):
        pair = i + 1, first + i
        r.round += 1
        r.event(pair, False, 1, n + 2 if i else n + 3)
        r.event(pair, True, 1, n + 2)
    pair = n + 1, first
    r.round += 1
    r.event(pair, False, 1, 0, True)
    r.event(pair, True, 2, 0)
    pair = 1, first
    r.cell(pair)
    for k in (2, 3):
        r.round += 1
        r.event(pair, True, k + 1, k)
        r.event(pair, False, k, 0, k == 3)
    r.verdict("exhaust")
    if denied:
        for s in range(1, n + 3):
            for j in range(n):
                if s == 1 and j == 0:
                    continue
                r.cell((s, first + j))
                if s in (1, n + 1):
                    r.verdict("exhaust")
                elif s == n + 2 or (not j and s in (2, 3)):
                    r.verdict("reverse")
                else:
                    r.verdict("meet")
    return r.digests()
