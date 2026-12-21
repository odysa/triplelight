"""Couple active/retired index choices without changing degrees or the visible prefix."""
from collections import Counter

from .probe_traces import _Replay
from .rent import replay
from .walks import Snapshot


class Family:
    """Every world has the same terms, degree arrays, initial postings and axis weights."""

    def __init__(self, n, lengths):
        self.n = n
        self.lengths = lengths
        self.padding = 4 * n + 2 * sum(lengths)
        self._next = 2 + self.padding
        self.x, self.s, self.t = (self._allocate(n) for _ in range(3))
        self.private = [(self._one(), self._one()) for _ in range(n)]
        self.arms = [(self._one(), self._allocate(length + 1), self._one(), self._one())
                     for length in lengths]
        self.degree = None

    def _allocate(self, n):
        self._next += n
        return range(self._next - n, self._next)

    def _one(self):
        return self._allocate(1)[0]

    def _graph(self, long, cheap):
        edges = set(zip(self.s, self.x, strict=True))
        edges.update((u, 1) for u in range(2, 2 + self.padding))
        edges.update((1, t) for t in self.t)
        edges.update((x, 1) for x in self.x)
        edges.update(self.private)

        def swap(x, v, y, w):
            edges.remove((x, v))
            edges.remove((y, w))
            edges.add((x, w))
            edges.add((y, v))

        for root, chain, donor, sink in self.arms:
            edges.add((root, chain[0]))
            edges.add((donor, sink))
            edges.update(zip(chain[:-1], chain[1:], strict=True))
        for i, (index, length) in long.items():
            root, chain, donor, sink = self.arms[index]
            swap(self.x[i], 1, root, chain[0])
            if not 1 <= length < len(chain):
                raise ValueError("invalid truncated arm")
            if length < len(chain) - 1:
                swap(chain[length - 1], chain[length], donor, sink)
        for i in cheap:
            swap(self.x[i], 1, *self.private[i])
        degree = (Counter(x for x, _ in edges), Counter(y for _, y in edges))
        if self.degree is None:
            self.degree = degree
        if self.degree != degree:
            raise ArithmeticError("degree arrays changed")
        return Snapshot(range(1, self._next), edges)

    def tape(self, long, cheap):
        """long maps a row to (arm, length). cheap lists other negative rows."""
        graph = self._graph(long, cheap)
        closure = graph.closure(self.s, True, False)
        positive = self.n - len(long) - len(cheap)
        length = sum(v for _, v in long.values())
        events = 6 * self.n + 4 * (self.n - positive + length)
        saved = None
        for plan, mode in (("retire", "any"), ("switch", "paid"), ("switch", "full")):
            job = _Replay(graph, False, False)
            for s, t in zip(self.s, self.t, strict=True):
                job.match((s, t))
            visits, decisions, _ = replay(job, self.s, self.t, closure, plan, mode=mode)
            expected = self.n + (self.n - 1) * positive if plan == "retire" else self.n
            if len(visits) != expected or len(job.events) != events:
                raise ArithmeticError("call or event formula disagrees")
            if saved is not None and saved != job.events:
                raise ArithmeticError("eager order changed")
            if any(value != (t in closure[s]) for _, s, t, _, value in decisions):
                raise ArithmeticError("wrong closure sign")
            saved = job.events
        return saved


def deterministic(n=6, mandatory=3, maximum=7):
    """Check every intermediate release time and every possible next activation row."""
    family = Family(n, (mandatory, maximum))
    head = {0: (0, mandatory)}
    normal = family.tape(head, ())
    checks = 0
    for k in range(n - 1):
        i = k + 1
        start = 2 * n + 4 * mandatory + 8 + 4 * k
        expensive = family.tape({**head, i: (1, maximum)}, range(i + 1, n))
        if normal[:start] != expensive[:start]:
            raise ArithmeticError("early shock distinction")
        resumed = {}
        for paid in range(4 * maximum + 9):
            length = min(maximum, max(1, paid // 4))
            if length not in resumed:
                arms = {**head, i: (1, length)}
                resumed[length] = [family.tape(arms, range(j, n)) for j in range(i + 1, n + 1)]
            continuations = resumed[length]
            ordinary = continuations[-1]
            cutoff = start + paid
            if ordinary[:cutoff] != expensive[:cutoff]:
                raise ArithmeticError("release sees the truncation")
            through = start + 4 * length + 8
            if not 0 <= through - cutoff <= 12:
                raise ArithmeticError("excess continuation cost")
            for j, alternate in enumerate(continuations):
                end = through + 4 * j
                if ordinary[:end] != alternate[:end] or len(alternate) - cutoff > 12 + 8 * n:
                    raise ArithmeticError("reactivation sees the cheap suffix")
                checks += 1
    return dict(n=n, mandatory=mandatory, maximum=maximum, checks=checks)


def stages(n, radix, depth):
    """Couple each stage with its positive and cheap continuation."""
    lengths = [n * radix ** (2 * i) for i in range(1, depth + 1)]
    hits = [radix ** (2 * i - 1) for i in range(1, depth + 1)]
    if sum(hits) + depth > n:
        raise ValueError("not enough rows")
    family = Family(n, lengths)
    arms = {}
    i = 0
    for index, (k, length) in enumerate(zip(hits, lengths, strict=True)):
        i += k
        arms[i] = (index, length)
        i += 1
    shared = family.tape(arms, ())
    clocks = []
    for j, row in enumerate(arms):
        earlier = {k: v for k, v in arms.items() if k < row}
        positive = family.tape(earlier, ())
        negative = family.tape({**earlier, row: arms[row]}, range(row + 1, n))
        end = 2 * n + 4 * sum(hits[:j + 1]) + 8 * j + 4 * sum(lengths[:j])
        after = end + 8 + 4 * lengths[j]
        if positive[:end] != shared[:end] or negative[:after] != shared[:after]:
            raise ArithmeticError("stage prefix distinguishable")
        clocks.append([len(positive), end, after, len(negative)])
    return dict(n=n, radix=radix, depth=depth, clocks=clocks)
