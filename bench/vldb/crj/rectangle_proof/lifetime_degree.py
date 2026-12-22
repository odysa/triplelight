"""Mutual first partners with one retained unit per ordered endpoint."""
from .lifetime_channels import Channels


def pairs(d):
    if len(d.rows) != len(d.cols) or any(
        d.cols[line[0]][0] != i for i, line in enumerate(d.rows)
    ):
        raise ValueError("expected a mutual-first perfect matching")
    return [(i, line[0]) for i, line in enumerate(d.rows)]


def thin(d):
    """Exact peak and schedule with at most two partners per endpoint."""
    match = pairs(d)
    if any(len(line) > 2 for axis in (d.rows, d.cols) for line in axis):
        raise ValueError("too many partners")
    order = []
    peak = 2 if match else 0
    # Each extra cell goes from a larger row index to its column's
    # smaller matched index. A path starts where there is no incoming cell.
    for i, j in match:
        if len(d.cols[j]) > 1:
            continue
        current = i
        order.append(match[current])
        while len(d.rows[current]) > 1:
            other = d.rows[current][1]
            previous, current = current, d.cols[other][0]
            order.append(match[current])
            order.append((previous, other))
            peak = 3
    return peak, order


class Transfer:
    """Alternating demand paths impose each queue's local order."""

    def __init__(self, n, edges):
        edges = {tuple(sorted(e)) for e in edges}
        self.block = 4*(n+len(edges))+5
        self.graph = Channels(n, edges, block=self.block, parallel=1)
        lines = self.graph.queues()
        boundary = self.graph.shore
        self.paths = len(lines)
        self.tokens = self.graph.size
        self._pad = self.tokens+boundary
        self._offset = self._pad+self.tokens
        self.n = self._offset+self._pad
        self._positions = []
        self._start = []
        self._end = []
        for side in lines[:boundary], lines[boundary:]:
            place = [0]*self.tokens
            head = self._pad
            for line in side:
                self._start.append(head)
                for token in line:
                    place[token] = head
                    head += 1
                self._end.append(head)
            self._positions.append(place)

    def first(self):
        result = set(zip(*self._positions))
        for i in range(self._pad):
            result.update(((i, self._offset+i), (self._offset+i, i)))
        return result

    def cells(self):
        result = self.first()
        for line, (start, stop) in enumerate(zip(self._start, self._end)):
            side, rank = divmod(line, self.graph.shore)
            for p in range(start, stop):
                j = self._offset+p-self._pad+rank
                if side:
                    result.update(((j, p), (j+1, p)))
                else:
                    result.update(((p, j), (p, j+1)))
        return result

    def introductions(self):
        """Entry touch of the final primary in each sender's group."""
        return {(i, self._offset+i-self._pad+v): v
                for v, start in enumerate(self._start[:self.graph.n])
                for i in (start+self.block-1,)}

    def schedule(self, vertices):
        opened = set()
        for line, token in self.graph.schedule(vertices):
            if token not in opened:
                opened.add(token)
                yield self._positions[0][token], self._positions[1][token]
            side, rank = divmod(line, self.graph.shore)
            p = self._positions[side][token]
            for step in range(2):
                j = p-self._pad+rank+step
                if step or p == self._start[line]:
                    yield (self._offset+j, j) if side else (j, self._offset+j)
                yield (self._offset+j, p) if side else (p, self._offset+j)
