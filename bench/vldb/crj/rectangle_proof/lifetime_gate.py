"""An invariant mutual-first perfect matching on sparse, all-positive path demand."""


class Gate:
    """Each bit changes two unpaid interior positions on each axis."""

    def __init__(self, bits):
        self.bits = tuple(bits)
        if not self.bits or any(bit not in (0, 1) for bit in self.bits):
            raise ValueError("use a nonempty binary mask")
        k = len(self.bits)
        self.n = 4*k+7
        self._a, self._end = 2*k+2, self.n-1
        # Each high group has a primary target, an alternate target, and
        # a private column to open the alternate's terminal source.
        self._high = tuple((bit, 2+i, 2+k+i, self._a+2+i, 3+i, 2*k+5+2*i)
                           for i, bit in enumerate(self.bits))
        self._low = tuple((3*k+4+j, k+3+j) for j in range(k+2))

    def first(self):
        a, end = self._a, self._end
        match = {(a, 0), (a+1, 1), (end, 2), (0, end), (1, end-1)}
        match.update(self._low)
        for _, source, other, finish, z, h in self._high:
            match.update(((source, h), (other, h+1), (finish, z)))
        return match

    def cells(self):
        result = self.first()
        a, end = self._a, self._end
        result.update(((a, end), (a+1, end-1)))
        for i, j in self._low:
            result.update(((i, end), (end, j)))
        for bit, _, _, finish, _, h in self._high:
            result.update(((a, h+1-bit), (a+1, h+bit), (finish, h+1), (end, h)))
        return result

    def schedule(self):
        """Open one side of each high group, finish the low pairs, then the other side."""
        a, end = self._a, self._end
        yield a, 0
        for bit, source, other, finish, z, h in self._high:
            if bit:
                yield source, h
                yield a, h
            else:
                yield other, h+1
                yield a, h+1
                yield finish, z
                yield finish, h+1
        yield 0, end
        yield a, end
        yield end, 2
        for i, j in self._low:
            yield i, j
            yield i, end
            yield end, j
        yield a+1, 1
        for bit, source, other, finish, z, h in self._high:
            if bit:
                yield end, h
                yield other, h+1
                yield a+1, h+1
                yield finish, z
                yield finish, h+1
            else:
                yield source, h
                yield a+1, h
                yield end, h
        yield 1, end-1
        yield a+1, end-1

    def factors(self):
        return hub(self.n, self.cells())


def hub(n, cells):
    """Integer edges for p, a and b. Private second neighbors preserve root roles."""
    arcs = []
    for i in range(n):
        s, t = i+2, i+n+2
        arcs.extend(((s, 1), (1, t), (s, s+2*n), (t+2*n, t)))
    left, right = [], []
    for tag, (i, j) in enumerate(sorted(cells), 4*n+2):
        left.append((i+2, tag))
        right.append((tag, n+j+2))
    return arcs, left, right
