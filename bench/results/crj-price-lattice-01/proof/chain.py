"""An integer affine description of the positively priced cap coordinates."""

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from itertools import accumulate
from math import lcm


SOURCE, SINK = -2, -1


def require(ok, label):
    if not ok:
        raise ValueError(label)


@dataclass(frozen=True)
class Face:
    """Free residual components are numbered with successors first.

    blocks maps milestone vertices to component numbers or fixed sides.
    requires retains auxiliary components and direct dependencies only.
    """

    blocks: tuple
    requires: tuple

    def close(self, mask):
        require(0 <= mask < 1 << len(self.requires), "unknown component")
        for i in reversed(range(len(self.requires))):
            if mask >> i & 1:
                for j in self.requires[i]:
                    mask |= 1 << j
        return mask

    def pending(self, network, inspected):
        """A milestone can be bought unless it is forced to the opposite side."""
        return {
            root
            for root, chain in network.marks.items()
            if any(n > inspected[root] and self.blocks[v] != (SOURCE if root[0] == "f" else SINK)
                   for n, v in chain.items())
        }

    def lengths(self, network, mask):
        require(self.close(mask) == mask, "nonclosed cut")
        lengths = {}
        for root, chain in network.marks.items():
            take = 0
            for n, v in chain.items():
                i = self.blocks[v]
                source_side = i == SOURCE or (i >= 0 and bool(mask >> i & 1))
                if source_side == (root[0] == "r"):
                    take = max(take, n)
            lengths[root] = take
        return lengths

    def check(self, draws, heights):
        require(type(draws) is int and draws > 0, "invalid draw count")
        require(len(heights) == len(self.requires), "missing component")
        for i, h in enumerate(heights):
            require(type(h) is int and 0 <= h <= draws, "invalid height")
            require(all(h <= heights[j] for j in self.requires[i]), "violated implication")

    def schedule(self, draws, heights):
        """Emit equal-draw threshold cuts with positive repetition counts."""
        self.check(draws, heights)
        previous = 0
        for level in sorted({draws, *heights} - {0}):
            mask = sum(1 << i for i, h in enumerate(heights) if h >= level)
            yield mask, level - previous
            previous = level

    def totals(self, network, caps, draws, heights):
        """The threshold schedule achieves all of these cap totals together."""
        self.check(draws, heights)
        side = (*heights, draws, 0)
        result = [0] * len(caps)
        for reverse, groups in enumerate(network.groups):
            for owners, count in groups.items():
                frequencies = [side[self.blocks[v]] for v in owners]
                if not reverse:
                    frequencies = [draws - h for h in frequencies]
                sums = list(accumulate(sorted(frequencies, reverse=True), initial=0))
                for j, k in enumerate(caps):
                    result[j] += count * sums[min(k, len(owners))]
        return tuple(result)

    def modular(self, network, caps):
        """Optional exact test for additional coordinates on this compiled face."""
        def at(mask):
            heights = tuple(mask >> i & 1 for i in range(len(self.requires)))
            return self.totals(network, caps, 1, heights)

        valid = set(caps)
        full = (1 << len(self.requires)) - 1
        for i in range(len(self.requires)):
            bit = 1 << i
            least = self.close(bit) ^ bit
            greatest = full ^ bit
            for j, successors in enumerate(self.requires):
                if any(not (greatest >> s & 1) for s in successors):
                    greatest &= ~(1 << j)
            early = subtract(at(least | bit), at(least))
            late = subtract(at(greatest | bit), at(greatest))
            for k, a, b in zip(caps, early, late, strict=True):
                require(a >= b, "non-submodular cap")
                if a != b:
                    valid.discard(k)
        return valid


def residual_face(graph, residual, stop):
    """Two terminal closures and iterative Kosaraju on the remaining graph."""
    n = len(graph.edges)
    require(2 <= stop <= n and len(residual) == len(graph.to), "malformed residual")

    def neighbors(u, reverse=False):
        for edge in graph.edges[u]:
            if residual[edge ^ reverse]:
                yield graph.to[edge]

    def flood(start, reverse=False):
        seen = bytearray(n)
        stack = [start]
        seen[start] = 1
        while stack:
            for v in neighbors(stack.pop(), reverse):
                if not seen[v]:
                    seen[v] = 1
                    stack.append(v)
        return seen

    src, snk = flood(0), flood(1, True)
    require(not src[1], "augmenting path")
    block = [SOURCE if src[v] else SINK if snk[v] else None for v in range(n)]
    seen = bytearray(x is not None for x in block)
    order = []
    for u in range(n):
        if seen[u]:
            continue
        seen[u] = 1
        stack = [(u, neighbors(u, True))]
        while stack:
            v = next(stack[-1][1], None)
            if v is None:
                order.append(stack.pop()[0])
            elif not seen[v]:
                seen[v] = 1
                stack.append((v, neighbors(v, True)))

    requires = []
    for u in reversed(order):
        if block[u] is not None:
            continue
        i = len(requires)
        successors = set()
        stack = [u]
        block[u] = i
        while stack:
            for v in neighbors(stack.pop()):
                if block[v] is None:
                    block[v] = i
                    stack.append(v)
                elif 0 <= block[v] < i:
                    successors.add(block[v])
        requires.append(tuple(sorted(successors)))
    return Face(tuple(block[:stop]), tuple(requires))


def subtract(a, b):
    return tuple(x - y for x, y in zip(a, b, strict=True))


@dataclass(frozen=True)
class Affine:
    origin: tuple
    steps: tuple

    def totals(self, draws, heights):
        answer = [draws * value for value in self.origin]
        for row, h in zip(self.steps, heights, strict=True):
            for j, change in enumerate(row):
                answer[j] += h * change
        return tuple(answer)

    def period(self, target):
        """Least positive D passing the lattice condition, or None if impossible."""
        residual = tuple(map(Fraction, subtract(target, self.origin)))
        period = 1
        for row in basis(self.steps):
            pivot = next(j for j, n in enumerate(row) if n)
            coefficient = residual[pivot] / row[pivot]
            period = lcm(period, coefficient.denominator)
            residual = subtract(residual, (coefficient * n for n in row))
        return None if any(residual) else period


def basis(rows):
    """Small-instance row Hermite reduction using only unimodular operations."""
    a = [list(row) for row in rows if any(row)]
    if not a:
        return ()
    rank = 0
    for j in range(len(a[0])):
        for i in range(rank + 1, len(a)):
            while a[i][j]:
                q = a[rank][j] // a[i][j]
                a[rank], a[i] = a[i], [x - q*y for x, y in zip(a[rank], a[i], strict=True)]
        if not a[rank][j]:
            continue
        if a[rank][j] < 0:
            a[rank] = [-x for x in a[rank]]
        for i in range(rank):
            q = a[i][j] // a[rank][j]
            a[i] = [x - q*y for x, y in zip(a[i], a[rank], strict=True)]
        rank += 1
        if rank == len(a):
            break
    return tuple(map(tuple, a[:rank]))


def _chain(network, face, caps):
    """Evaluate successive differences along the chain without copying cuts."""
    origin = [0] * len(caps)
    steps = [[0] * len(caps) for _ in face.requires]
    for reverse, groups in enumerate(network.groups):
        for owners, count in groups.items():
            multiplicity = Counter(face.blocks[v] for v in owners)
            m = multiplicity[SOURCE] if reverse else len(owners) - multiplicity[SOURCE]
            for j, k in enumerate(caps):
                origin[j] += count * min(k, m)
            for i in sorted(i for i in multiplicity if i >= 0):
                after = m + multiplicity[i] * (1 if reverse else -1)
                for j, k in enumerate(caps):
                    steps[i][j] += count * (min(k, after) - min(k, m))
                m = after
    return Affine(tuple(origin), tuple(map(tuple, steps)))


def solve(network, prices, verify_flow):
    """Use the price game's callback to retain the verified residual graph."""
    caps, weights = zip(*prices, strict=True)
    require(all(type(x) is int and x > 0 for x in (*caps, *weights)), "nonpositive price")
    require(tuple(sorted(set(caps))) == caps, "unsorted or duplicate cap")
    require(1 + network.events * sum(weights) < 1 << 64, "backend callback unavailable")
    face = None

    def capture(graph, source, sink):
        nonlocal face
        require((source, sink) == (0, 1), "unexpected terminals")
        original = graph.capacity.copy()
        proposal = graph.cut(source, sink)
        residual, graph.capacity = graph.capacity, original
        checked = verify_flow(graph, source, sink, residual[1::2])
        require(checked == proposal, "flow mismatch")
        require(all(residual[e] + residual[e + 1] == original[e]
                    for e in range(0, len(residual), 2)), "residual mismatch")
        face = residual_face(graph, residual, network.next_node)
        return checked

    _, _, receipt = network.optimize(prices, capture)
    require(face is not None, "missing residual")
    affine = _chain(network, face, caps)

    def price(vector):
        return sum(c * w for c, w in zip(vector, weights, strict=True))

    require(price(affine.origin) == receipt["lower"], "incorrect base cut")
    require(all(price(step) == 0 for step in affine.steps), "nonconstant weighted price")
    return face, affine
