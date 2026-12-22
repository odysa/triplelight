"""Exact offline peak and witness for fixed queues with overlapping object lifetimes."""

from dataclasses import dataclass
from itertools import accumulate

from .ports import Ports


@dataclass(frozen=True)
class Use:
    """One atomic request. Private bytes after service plus simultaneous extra scratch."""

    labels: tuple
    private: int = 0
    scratch: int = 0


@dataclass(frozen=True)
class _Step:
    opens: tuple
    closes: tuple
    change: int
    scratch: int


def _compile(queue, ids):
    first, last = {}, {}
    for t, step in enumerate(queue):
        if any(type(n) is not int or n < 0 for n in (step.private, step.scratch)):
            raise ValueError("negative or nonintegral price")
        for label in step.labels:
            rank = ids[label]
            first.setdefault(rank, t)
            last[rank] = t
    opens = [[] for _ in queue]
    closes = [[] for _ in queue]
    for rank, t in first.items():
        opens[t].append(rank)
        closes[last[rank]].append(rank)
    previous = 0
    steps = []
    for i, step in enumerate(queue):
        steps.append(_Step(tuple(opens[i]), tuple(closes[i]), step.private-previous, step.scratch))
        previous = step.private
    return steps


def _profiles(queue, costs, need, hold):
    """Projected coordinates are zero. Unknown first use in the hidden queue lies past EOF."""
    first, last = [len(queue)+1]*len(costs), [0]*len(costs)
    settled, barrier = [0], [0]
    for t, event in enumerate(queue, 1):
        for label in event.opens:
            first[label] = t
        for label in event.closes:
            last[label] = t
        live = settled[-1] + event.change + sum(costs[a][0] for a in event.opens)
        refund = sum(costs[a][1] for a in event.closes if not need[a])
        settled.append(live-refund)
        barrier.append((live if hold else live-refund) + event.scratch)
    return list(zip(first, last)), settled, barrier


class Queues:
    """Each key is charged once on first use. The last user releases the specified refund."""

    def __init__(self, queues, costs, *, hold=True):
        self.costs = list(costs.values())
        self.hold = hold
        for w, r in self.costs:
            if type(w) is not int or type(r) is not int or not 0 <= r <= w:
                raise ValueError("invalid object charge or refund")
        queues = [tuple(row) for row in queues] or [()]
        self.longest = max(range(len(queues)), key=lambda i: len(queues[i]))
        ids = {label: j for j, label in enumerate(costs)}
        projected = [_compile(row, ids) for row in queues]
        hidden = projected.pop(self.longest)
        self.queues = projected
        self.need = [0]*len(ids)
        self.common = not hold
        for queue in projected:
            for step in queue:
                for label in step.closes:
                    self.need[label] += 1
                if step.scratch:
                    self.common = False
        self.hidden, self.cost, self.barrier = _profiles(hidden, self.costs, self.need, hold)
        self.strides = list(accumulate((len(row)+1 for row in projected),
                                       lambda a, b: a*b, initial=1))
        self.states = self.strides.pop()
        self.upper = (sum(w for w, _ in self.costs)
                      + sum(max((x.private for x in row), default=0) for row in queues)
                      + max((x.scratch for row in queues for x in row), default=0))

    def _advance(self, at, ports):
        """Least significant digit first. Every rewind reverses an earlier increment."""
        for i, row in enumerate(self.queues):
            if at[i] < len(row):
                ports.cross(row[at[i]], 1)
                at[i] += 1
                return
            for step in reversed(row):
                ports.cross(step, -1)
            at[i] = 0
        raise AssertionError("projected grid overflow")

    def _ingress(self, at, ports, front):
        """Maximize affordable arrival along one of the projected predecessor edges."""
        maximum, chosen = -1, None
        for i, t in enumerate(at):
            if not t:
                continue
            previous = front[-self.strides[i]]
            if previous <= maximum:
                continue
            cut = previous if self.common else ports.vertical(self.queues[i][t-1], previous)
            if cut > maximum:
                maximum, chosen = cut, i
        if self.common and chosen is not None:
            maximum = ports.vertical(self.queues[chosen][at[chosen]-1], maximum)
        return maximum, chosen

    def _unwind(self, choices):
        """Earlier clippings are nested minima. Truncate at most once per emitted step."""
        reverse = []
        rank, z = self.states-1, len(self.cost)-1
        while rank:
            cut, i = choices[rank]
            crossing = min(cut, z)
            reverse.extend([self.longest]*(z-crossing))
            reverse.append(i + (i >= self.longest))
            z = crossing
            rank -= self.strides[i]
        reverse.extend([self.longest]*z)
        return tuple(reversed(reverse))

    def decide(self, cap, *, trace=False):
        """Return None if infeasible, otherwise the queue ID word (or () without trace)."""
        if type(cap) is not int:
            raise ValueError("nonintegral threshold")
        if cap < 0:
            return None
        ports = Ports(self, cap)
        at = [0]*len(self.queues)
        choices = [None]
        front = [ports.horizontal(0)]
        for _ in range(1, self.states):
            self._advance(at, ports)
            cut, i = self._ingress(at, ports, front)
            front.append(-1 if cut < 0 else ports.horizontal(cut))
            if trace:
                choices.append((cut, i))
        if front[-1] != len(self.cost)-1:
            return None
        return self._unwind(choices) if trace else ()

    def optimum(self):
        low, high = -1, self.upper
        while low+1 < high:
            middle = (low+high)//2
            if self.decide(middle) is None:
                low = middle
            else:
                high = middle
        return high, self.decide(high, trace=True)
