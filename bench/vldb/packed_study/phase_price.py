"""Static read-only grouping. This is a cost model, never a runtime selector."""
from collections import Counter
from itertools import accumulate, pairwise

from role_checks import require


class Geometry:
    """One consecutive rank order, positive byte widths, one common call cap."""
    def __init__(self, widths, cap, maximum, call):
        require(all(type(v) is int for v in (cap, maximum, call)) and 0 < maximum <= cap and call >= 0,
                "invalid price, capacity or maximum")
        widths = tuple(widths)
        require(all(type(w) is int and 0 < w <= maximum for w in widths), "invalid frame")
        self.offset = tuple(accumulate(widths, initial=0))
        self.cap = cap
        self.call = call
        self.period = cap - maximum + 1

    def points(self, ranks):
        prior = -1
        for rank in ranks:
            require(type(rank) is int and prior < rank < len(self.offset) - 1, "unsorted or absent rank")
            prior = rank
            yield self.offset[rank], self.offset[rank + 1]

    def plan(self, ranks, phase):
        """Yield feasible half-open byte intervals. At a gap tie avoid overreading."""
        require(type(phase) is int and 0 <= phase < self.period, "invalid phase")
        start = previous = end = None
        for pos, stop in self.points(ranks):
            bucket = (pos + phase) // self.period
            if previous is not None and (bucket != previous or pos - end >= self.call):
                yield start, end
                start = None
            if start is None:
                start = pos
            end, previous = stop, bucket
        if start is not None:
            yield start, end

    def scaled_mean(self, ranks):
        """Exact expected cost multiplied by the period. Linear time, constant working space."""
        previous = end = None
        total = 0
        for pos, stop in self.points(ranks):
            total += (stop - pos + self.call) * self.period
            if end is not None:
                share = max(0, self.period - (pos - previous))
                total -= max(0, self.call - (pos - end)) * share
            previous, end = pos, stop
        return total

    def choose(self, weighted):
        """Minimize summed grouping cost over one common phase. Return phase and price."""
        changes, base = Counter(), 0
        for weight, ranks in weighted:
            require(type(weight) is int and weight >= 0, "invalid weight")
            points = tuple(self.points(ranks))
            base += weight * sum(end - pos + self.call for pos, end in points)
            for (x, end), (y, _) in pairwise(points):
                saving = weight * (self.call - (y - end))
                if saving <= 0 or y - x >= self.period:
                    continue
                if x // self.period == y // self.period:
                    base -= saving
                # As the phase advances, y crossing a boundary loses the
                # saving, x crossing restores it. Phase zero is in base.
                changes[-y % self.period] += saving
                changes[-x % self.period] -= saving
        best, phase = base, 0
        for key, delta in sorted(changes.items()):
            if key:
                base += delta
                if base < best:
                    best, phase = base, key
        return phase, best
