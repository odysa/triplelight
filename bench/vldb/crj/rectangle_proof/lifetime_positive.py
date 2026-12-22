"""All-positive degree-three charged traversal through two directed families."""
from .lifetime_signals import _ports
from .lifetime_sparse import Demand, Profile


def _primary(side, i):
    return 4, side, i


def _head(side, i):
    return 1, side, i


def _slot(side, e):
    return 2, side, e


def _merge(side, j, e):
    return 9, side, j, e


class _Builder:
    """IDs sort by layer, family, and within-family rank."""
    def __init__(self):
        self.arcs = set()
        self.steps = {}
        self.tasks = {}

    def arm(self, side, job, pairs):
        order = self.tasks[job] = []
        for x, y, price in pairs:
            cell = (y, x) if side else (x, y)
            order.append(cell)
            self.steps[cell] = price, price

    def path(self, side, x, y):
        self.arcs.add((y, x) if side else (x, y))

    def primary(self, side, i, terminal):
        p = _primary(side, i)
        h = 0, side, i, 0
        a = _head(side, i)
        self.arm(side, ("open", side, i), ((p, h, 5), (p, a, 0)))
        self.arm(side, ("close", side, i), ((p, terminal, 0),))
        self.path(side, p, a)
        for k in range(3):
            self.path(side, p, (7, side, i, k))
        for k in range(4):
            self.path(side, (7, side, i, k+3), h)
        self.path(side, p, terminal)
        self.path(side, terminal, h)

    def send(self, side, e, previous):
        sender = 5, side, e
        h = 0, side, e, 1
        slot = _slot(side, e)
        self.arm(side, ("send", side, e), (
            (sender, h, 2), (sender, previous, 0), (sender, slot, 0)))
        self.path(side, sender, previous)
        self.path(side, sender, slot)
        self.path(side, (0, side, e, 3), h)
        self.path(side, slot, h)

    def receive(self, side, e, previous, end):
        row = 6, side, e
        column = 3, side, e
        h = 0, side, e, 2
        slot = _slot(side, e)
        self.arm(side, ("deliver", side, e), (
            (row, h, 1), (row, slot, 0), (row, column, 2),
            (previous, column, 0), (end, column, 0)))
        self.path(side, row, slot)
        self.path(side, slot, h)
        self.path(side, row, (8, side, e))
        self.path(side, row, end)
        self.path(side, previous, column)
        self.path(side, end, column)

    def number(self):
        symbols = sorted({x for pair in self.arcs for x in pair})
        labels = {x: i for i, x in enumerate(symbols, 1)}
        p = [(labels[x], labels[y]) for x, y in sorted(self.arcs)]
        base = len(labels)
        for i in range(1, base+1):
            p.extend(((i, base+i), (2*base+i, i)))
        row, col = (sorted({labels[pair[k]] for pair in self.steps}) for k in range(2))
        indices = [{v: i for i, v in enumerate(axis)} for axis in (row, col)]
        renumber = {c: tuple(indices[k][labels[x]] for k, x in enumerate(c))
                    for c in self.steps}
        steps = {renumber[c]: fees for c, fees in self.steps.items()}
        d = Demand(len(row), len(col), sorted(steps))
        policy = Profile(d, steps, ((0,)*len(row), (0,)*len(col)))
        tasks = {job: [renumber[c] for c in calls] for job, calls in self.tasks.items()}
        left = []
        right = []
        for w, (i, j) in enumerate(d.positions(), 3*base+1):
            left.append((row[i], w))
            right.append((w, col[j]))
        return policy, tasks, (p, left, right)


class Positive:
    def __init__(self, n, arcs):
        self.n = n
        self.wings = wings = _ports(n, tuple(arcs))
        self.sent = {}
        self.incoming = {}
        builder = _Builder()
        for side, edges in enumerate(wings):
            for e, (i, j) in enumerate(edges):
                sent = self.sent.setdefault((side, i), [])
                incoming = self.incoming.setdefault((1-side, j), [])
                start = _slot(side, sent[-1]) if sent else _head(side, i)
                prev = incoming[-1] if incoming else -1
                builder.send(side, e, start)
                builder.receive(side, e, _merge(side, j, prev), _merge(side, j, e))
                sent.append(e)
                incoming.append(e)
        for (side, i), incoming in self.incoming.items():
            builder.primary(side, i, _merge(1-side, i, incoming[-1]))
        self.profile, self.tasks, self.factors = builder.number()

    def schedule(self, order):
        waiting = {x: len(group) for x, group in self.incoming.items()}
        active = set()
        for v in order:
            for side, i in ((0, 2*v), (1, v), (0, 2*v+1)):
                yield from self.tasks["open", side, i]
                active.add((side, i))
                ready = [(side, i)] if not waiting[side, i] else []
                for e in self.sent[side, i]:
                    yield from self.tasks["send", side, e]
                    target = 1-side, self.wings[side][e][1]
                    waiting[target] -= 1
                    if target in active and not waiting[target]:
                        ready.append(target)
                for s, j in ready:
                    for e in self.incoming[s, j]:
                        yield from self.tasks["deliver", 1-s, e]
                    yield from self.tasks["close", s, j]
                    active.remove((s, j))
