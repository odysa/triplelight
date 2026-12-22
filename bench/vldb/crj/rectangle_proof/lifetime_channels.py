"""Exact separation encoded by pairs of fixed sequences on opposite shores."""


class Channels:
    """A primary link per vertex and independent three-link paths per relation."""

    def __init__(self, n, edges, *, block=1, parallel=2):
        pairs = sorted({tuple(sorted(e)) for e in edges})
        if n < 1 or any(not 0 <= i < j < n for i, j in pairs):
            raise ValueError("expected a simple graph on 0,...,n-1")
        if min(block, parallel) < 1:
            raise ValueError("empty group")
        self.n, self.block = n, block
        arcs = sorted(pairs+[(y, x) for x, y in pairs]+[(i, i) for i in range(n)])
        self.links = tuple(p for p in arcs for _ in range(parallel))
        self._send = [[] for _ in range(n)]
        self._receive = [[] for _ in range(n)]
        for h, (v, u) in enumerate(self.links):
            self._send[v].append(h)
            self._receive[u].append(h)
        self.shore = n+len(self.links)
        self.size = (n+3*len(self.links))*block

    def _group(self, v):
        return range(v*self.block, (v+1)*self.block)

    def _part(self, h, leg):
        return self._group(self.n+3*h+leg)

    def queues(self):
        left = [list(self._group(v)) for v in range(self.n)]
        right = [[] for _ in range(self.n)]
        for h, (v, u) in enumerate(self.links):
            x, z, y = (self._part(h, j) for j in range(3))
            left[v].extend(x)
            right[u].extend(y)
            left.append([*z, *y])
            right.append([*x, *z])
        for v in range(self.n):
            right[v].extend(self._group(v))
        return left+right

    def schedule(self, vertices):
        """Emit (line, label) pairs, clearing corresponding channel labels immediately."""
        pi = tuple(vertices)
        if sorted(pi) != list(range(self.n)):
            raise ValueError("expected a vertex permutation")
        pending = list(map(len, self._receive))
        for v in pi:
            for token in self._group(v):
                yield v, token
            for h in self._send[v]:
                first = self.shore+self.n+h
                for token in self._part(h, 0):
                    yield v, token
                    yield first, token
                for token in self._part(h, 1):
                    yield first, token
                    yield self.n+h, token
            for h in self._send[v]:
                u = self.links[h][1]
                pending[u] -= 1
                if not pending[u]:
                    output = self.shore+u
                    for channel in self._receive[u]:
                        for token in self._part(channel, 2):
                            yield self.n+channel, token
                            yield output, token
                    for token in self._group(u):
                        yield output, token
