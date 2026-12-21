"""One undo record per paid BFS event. The graph itself is read-only."""
from collections import deque

from .schedule import serve


class _Cursor:
    def __init__(self, root, edges):
        self.root = root
        self.edges = edges
        self.queue = deque([root])
        self.offset = 0
        self.arrived = set()
        self.history = []

    def _advance(self):
        u = self.queue[0]
        neighbors = self.edges.get(u, ())
        if self.offset == len(neighbors):
            self.history.append((None, self.queue.popleft()))
            self.offset = 0
            return
        v = neighbors[self.offset]
        self.offset += 1
        fresh = v not in self.arrived
        if fresh:
            self.arrived.add(v)
            if v != self.root:
                self.queue.append(v)
        self.history.append((v, fresh))

    def _undo(self):
        v, payload = self.history.pop()
        if v is None:
            self.queue.appendleft(payload)
            self.offset = len(self.edges.get(payload, ()))
        else:
            self.offset -= 1
            if payload:
                self.arrived.remove(v)
                if v != self.root and self.queue.pop() != v:
                    raise ArithmeticError("queue suffix differs from the discovery log")

    def resize(self, length):
        while len(self.history) > length:
            self._undo()
        while len(self.history) < length:
            self._advance()


def execute(graph, rows, capacity, policy, *, plus=True, inverse=False, meeting=True, scheduler=serve):
    """Return one Boolean per binding and the full event charge, including replay."""
    edges = graph.orient(inverse)
    active = {}, {}

    def resize(side, root, length):
        cursors = active[side]
        if length == 0:
            del cursors[root]
            return
        if root not in cursors:
            cursors[root] = _Cursor(root, edges[side])
        cursors[root].resize(length)

    def test(s, t, x, y):
        free = graph.free(s, t, plus)
        if free is not None:
            return free
        left = active[0].get(s)
        right = active[1].get(t)
        if (left and t in left.arrived) or (right and s in right.arrived):
            return True
        if meeting and left and right and not left.arrived.isdisjoint(right.arrived):
            return True
        if (left and not left.queue) or (right and not right.queue):
            return False
        return None

    return scheduler(rows, capacity, policy, test, resize)
