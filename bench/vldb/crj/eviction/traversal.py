"""One undo record per paid BFS event. The graph itself is read-only."""
from collections import deque

from .materialize import buffered
from .schedule import serve


class _Cursor:
    def __init__(self, root, edges):
        self.root = root
        self.edges = edges
        self.queue = deque([root])
        self.offset = 0
        self.arrived = {}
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
            self.arrived[v] = len(self.history) + 1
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
                del self.arrived[v]
                if v != self.root and self.queue.pop() != v:
                    raise ArithmeticError("queue suffix differs from the discovery log")

    def resize(self, length):
        while len(self.history) > length:
            self._undo()
        while len(self.history) < length:
            self._advance()


def _meets(left, right, x, y):
    if len(right.arrived) < len(left.arrived):
        left, right, x, y = right, left, y, x
    return any(i <= x and right.arrived.get(v, y + 1) <= y for v, i in left.arrived.items())


def execute(graph, rows, capacity, policy, *, plus=True, inverse=False, meeting=True, mode=None, scheduler=serve):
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
        if (left and left.arrived.get(t, x + 1) <= x) or (right and right.arrived.get(s, y + 1) <= y):
            return True
        if meeting and left and right and _meets(left, right, x, y):
            return True
        if ((left and not left.queue and len(left.history) <= x)
                or (right and not right.queue and len(right.history) <= y)):
            return False
        return None

    if mode is None:
        return scheduler(rows, capacity, policy, test, resize)
    return buffered(rows, capacity, policy, test, resize, mode=mode, independent=not meeting,
                    scheduler=scheduler)
