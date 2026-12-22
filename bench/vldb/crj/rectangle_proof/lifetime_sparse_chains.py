"""Exact offline tariff for nonforking task trees via maximum cumulative cost."""
from dataclasses import dataclass
from heapq import merge


@dataclass
class _Block:
    peak: int
    net: int
    cell: tuple | None
    tail: tuple

    def priority(self):
        # Smaller keys execute earlier. Keep each child list stable on ties.
        return (0, self.peak) if self.net <= 0 else (1, self.net-self.peak)

    def then(self, following):
        return _Block(max(self.peak, self.net+following.peak), self.net+following.net,
                      None, (following, self))

    def cells(self):
        jobs = [self]
        while jobs:
            part = jobs.pop()
            if part.cell is None:
                jobs.extend(part.tail)
            else:
                yield part.cell


def supports(demand):
    """At most one immediate successor of each request in the two partner lists."""
    return all(i == demand.cols[j][-1] or j == demand.rows[i][-1]
               for i, j in demand.positions())


def _blocks(profile):
    d = profile.support
    ready = {}
    closed = []
    for i, j in d.positions():
        cells = [key for key, live in (((0, i), j < d.rows[i][-1]), ((1, j), i < d.cols[j][-1]))
                 if live]
        if len(cells) > 1:
            raise ValueError("a real cell has two continuations")
        a, b = ready.pop((0, i), ()), ready.pop((1, j), ())
        chain = list(merge(a, b, key=_Block.priority)) if a and b else a or b or []
        fee = sum(profile.steps[i, j])
        last = _Block(fee, fee-profile.ends[i, j], (i, j), ())
        while chain and last.priority() < chain[-1].priority():
            last = chain.pop().then(last)
        chain.append(last)
        if cells:
            ready[cells[0]] = chain
        else:
            closed.append(chain)
    if ready:
        raise ArithmeticError("incomplete tree traversal")
    return merge(*closed, key=_Block.priority)


def solve(profile, *, order=None):
    """Construct a schedule and reprice every legal pre-release state in sequence."""
    d = profile.support
    a, b = [0]*len(d.rows), [0]*len(d.cols)
    live = peak = events = 0
    for block in _blocks(profile):
        start = live
        crest = 0
        for i, j in block.cells():
            if d.rows[i][a[i]] != j or d.cols[j][b[j]] != i:
                raise ArithmeticError("invalid comparator order")
            a[i] += 1
            b[j] += 1
            events += 1
            live += sum(profile.steps[i, j])
            crest = max(crest, live-start)
            live -= profile.ends[i, j]
            if order is not None:
                order.append((i, j))
        if (crest, live-start) != (block.peak, block.net):
            raise ArithmeticError("inconsistent compound job")
        peak = max(peak, start+crest)
    if events != len(profile.steps) or live != sum(map(sum, profile.rest)):
        raise ArithmeticError("offline terminal prices")
    return peak
