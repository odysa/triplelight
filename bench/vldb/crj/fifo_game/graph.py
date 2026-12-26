"""Generate immutable labelled relations and observe ordinary FIFO words."""

from collections import defaultdict, deque
from dataclasses import dataclass


def require(condition, message):
    if not condition:
        raise ValueError(message)


def natural(n):
    return type(n) is int and n >= 0


@dataclass(frozen=True)
class Batch:
    arcs: tuple
    roots: tuple
    goal: int

    def adjacency(self):
        require(self.roots and all(natural(x) and x for x in (*self.roots, self.goal)), "endpoints")
        out, incoming = defaultdict(list), defaultdict(list)
        for x, y in self.arcs:
            require(natural(x) and x and natural(y) and y, "sentinel label")
            out[x].append(y)
            incoming[y].append(x)
        for table in (out, incoming):
            for row in table.values():
                row.sort()
                require(len(row) == len(set(row)), "parallel edges")
        return out, incoming


def walk(adjacency, root, goal=None, closed=frozenset()):
    """Return (head, predecessor, child) cells. Zero marks START or END."""
    seen, queue = {root}, deque([root])
    while queue:
        head, last = queue.popleft(), 0
        if head in closed:
            continue
        for y in adjacency.get(head, ()):
            yield head, last, y
            if y == goal:
                return
            if y not in seen:
                seen.add(y)
                queue.append(y)
            last = y
        yield head, last, 0


def _spacing(count, a, block):
    if block == 0:
        return 0, 0
    # Global row numbers of all main central entries must avoid both
    # extremities. Inert self-loops act as one row in either sort order.
    modulus = next(d for d in range(3, block + 1)
                   if block % d == 0 and 0 < a % d < d - 1)
    return -(count * a) % modulus, -(2 * a + 1) % modulus


@dataclass(frozen=True)
class Family:
    """Any subset of short cycle lengths, and optionally globally aligned fences."""

    levels: tuple
    a: int
    block: int = 0

    def __post_init__(self):
        require(isinstance(self.levels, tuple) and self.levels, "nonempty levels")
        require(all(natural(k) and k for k in self.levels), "positive lengths")
        require(tuple(sorted(set(self.levels))) == self.levels, "increasing lengths")
        require(natural(self.a) and natural(self.block), "invalid guard or block size")
        if self.block:
            require(0 < self.a % self.block < self.block - 1, "visible posting center")

    def negative(self, side, length):
        require(natural(side) and side < 2, "unknown arm")
        require(natural(length) and length in self.levels, "not a candidate")
        return self._build(side, length)

    def reference(self):
        return self._build(None, None)

    def positive(self):
        return self._build(2, None)

    def _build(self, change, length):
        m, a = 2 * self.levels[-1], self.a
        pad, between = _spacing(2 * m, a, self.block)
        main = 4 * m * a + pad + 1
        stride = between + 1
        upper = main + 2 * m * stride
        arcs = [(v, v) for v in range(main - pad, main)]
        x, g = main, main + m * stride
        for side in (0, 1):
            for j in range(m):
                k = side * m + j
                label = main + k * stride
                # The second cycle is stored in transpose orientation.
                tail = (j + 1) % m
                if side == change and j in (length - 1, m - 1):
                    tail = 0 if j == length - 1 else length
                target = main + (side * m + tail) * stride
                uv = (target, label) if side else (label, target)
                if change == 2 and j == m - 1:
                    uv = (g, x) if side else (label, g + (m - 1) * stride)
                arcs.append(uv)
                for h in range(a):
                    for leaf in (1 + 2 * (k * a + h), upper + 2 * (k * a + h)):
                        arcs.extend([(label, leaf), (leaf + 1, label)])
                for spare in range(label + 1, label + stride):
                    arcs.append((spare, spare))
        return Batch(tuple(arcs), (x,), g)


def metadata(tables, a, block=0):
    """Labelled degrees, extreme IDs, per-posting and global row fences."""
    def ends(seq):
        if not block:
            return ()
        return tuple((seq[start], seq[min(start + block, len(seq)) - 1])
                     for start in range(0, len(seq), block))

    def project(table):
        listings, stream = [], []
        for head, row in sorted(table.items()):
            listings.append((head, len(row), tuple(row[:a]), tuple(row[-a:]) if a else (), ends(row)))
            if block:
                stream.extend((head, target) for target in row)
        return tuple(listings), ends(stream)

    return tuple(map(project, tables))


def _first(word):
    ranks = {}
    for rank, (_, _, y) in enumerate(word, 1):
        if y:
            ranks.setdefault(y, rank)
    return ranks


class Observation:
    """A full trace used only by the checker. Policies see the paid prefixes."""

    def __init__(self, graph):
        self.x, = graph.roots
        self.g = graph.goal
        self.adjacency = graph.adjacency()
        self.words = tuple(tuple(walk(table, root))
                           for table, root in zip(self.adjacency, (self.x, self.g)))
        self.first = tuple(map(_first, self.words))

    def difference(self, other, side):
        for n, (cell, seen) in enumerate(zip(self.words[side], other.words[side]), 1):
            if cell != seen:
                return n
        require(self.words[side] == other.words[side], "strict prefix of an exhausted word")
        return None

    def optimum(self, meeting, after=0):
        """Shortest joint proof after purchasing equal prefixes on both sides."""
        require(natural(after) and after <= min(map(len, self.words)), "invalid prefix")
        f, r = self.first
        if self.g not in f:
            require(self.x not in r and f.keys().isdisjoint(r), "negative reachability")
            return min(map(len, self.words)) + after
        require(self.x in r, "transpose reachability")
        answer = max(after, min(f[self.g], r[self.x])) + after
        if meeting:
            for y in f.keys() & r.keys():
                answer = min(answer, max(after, f[y]) + max(after, r[y]))
        return answer
