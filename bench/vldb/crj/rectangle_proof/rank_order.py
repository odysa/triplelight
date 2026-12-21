"""Find an ordinal excluding a first label and a union of promoted rank ranges.

Each histogram retains its live ranks only. This also supports witness
replacement without charging a slot per historical rank and label pair.
"""


class _Node:
    __slots__ = "rank", "count", "total", "height", "child"

    def __init__(self, rank):
        self.rank = rank
        self.count = self.total = self.height = 1
        self.child = [None, None]

    def update(self):
        a, b = self.child
        self.height = 1 + max(_height(a), _height(b))
        self.total = self.count + _weight(a) + _weight(b)

    def rotate(self, side):
        root = self.child[side]
        self.child[side] = root.child[1 - side]
        root.child[1 - side] = self
        self.update()
        root.update()
        return root


def _height(node):
    return node.height if node else 0


def _weight(node):
    return node.total if node else 0


def _balance(node):
    node.update()
    left, right = map(_height, node.child)
    if abs(left - right) > 1:
        side = int(right > left)
        child = node.child[side]
        if _height(child.child[side]) < _height(child.child[1 - side]):
            node.child[side] = child.rotate(1 - side)
        return node.rotate(side)
    return node


def _extract_low(node):
    if node.child[0] is None:
        return node, node.child[1]
    low, node.child[0] = _extract_low(node.child[0])
    return low, _balance(node)


def _adjust(node, rank, delta):
    if node is None:
        if delta != 1:
            raise ArithmeticError("removed an unknown rank")
        return _Node(rank)
    if node.rank == rank:
        node.count += delta
        if node.count < 0:
            raise ArithmeticError("negative rank multiplicity")
        if node.count:
            node.total += delta
            return node
        left, right = node.child
        if not right:
            return left
        root, tail = _extract_low(right)
        root.child = [left, tail]
        return _balance(root)
    side = int(rank > node.rank)
    node.child[side] = _adjust(node.child[side], rank, delta)
    return _balance(node)


def _below(node, rank):
    count = 0
    while node:
        if node.rank < rank:
            count += _weight(node.child[0]) + node.count
            node = node.child[1]
        else:
            node = node.child[0]
    return count


def _allowed(node, hidden):
    if node is None:
        return 0
    count = node.total
    for start, end in hidden:
        count -= _below(node, end + 1) - _below(node, start)
    return count


class Runs:
    """Maximal disjoint intervals of positive ranks in the current row."""

    def __init__(self):
        self._right = {}
        self._left = {}
        self._members = set()

    def add(self, rank):
        if rank in self._members:
            return
        self._members.add(rank)
        start = self._left.pop(rank - 1, rank)
        stop = self._right.pop(rank + 1, rank)
        self._right[start] = stop
        self._left[stop] = start

    def prefix(self):
        return ((1, self._right[1]),) if 1 in self._right else ()

    def intervals(self):
        return self._right.items()


class Ordinals:
    """One global and several sparse local rank histograms per ordinal segment."""

    def __init__(self, n, stats):
        self._n = n
        self._base = 1 << max(0, n - 1).bit_length()
        self._nodes = {}
        self._stats = stats
        for j in range(n):
            self._change(j, None, None, 0)

    def _change(self, j, label, before, after):
        i = self._base + j
        self._stats.updates += 1
        while i:
            key = i, label
            root = self._nodes.get(key)
            if before is not None:
                root = _adjust(root, before, -1)
            if after is not None:
                root = _adjust(root, after, 1)
            self._nodes[key] = root
            i //= 2
        self._stats.histograms = len(self._nodes)

    def block(self, j, label, rank):
        self._change(j, label, None, rank)

    def transfer(self, j, before, after, labels):
        self._change(j, None, before, after)
        for label in labels:
            self._change(j, label, before, after)

    def successor(self, start, label, hidden):
        """Scan the suffix decomposition, then descend its first nonempty segment."""
        self._stats.lookups += 1
        self._stats.width = max(self._stats.width, len(hidden))
        if start >= self._n:
            return self._n

        def available(index):
            self._stats.segments += 1
            self._stats.interval_checks += len(hidden)
            total = _allowed(self._nodes.get((index, None)), hidden)
            local = _allowed(self._nodes.get((index, label)), hidden)
            if not 0 <= local <= total:
                raise ArithmeticError("invalid local deletion count")
            return total > local

        i = self._base + start
        while True:
            while i % 2 == 0:
                i //= 2
            if available(i):
                while i < self._base:
                    i *= 2
                    if not available(i):
                        i += 1
                return i - self._base
            i += 1
            if i & (i - 1) == 0:
                return self._n
