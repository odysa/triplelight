"""Price output intervals using the vacancy just before and after each event."""
from dataclasses import dataclass

from output_schedule import ENTRY
from pool_model import PAGES, pages
from stream_certificate import require


def vacancy(beta=8, budget=PAGES):
    """Shortest paths from zero with admissible positive jumps of one and two."""
    require(type(budget) is int and budget >= 1 and type(beta) is int, "invalid tariff")
    values = [0, 1]
    for d in range(2, budget+1):
        values.append(d+min(values[-1], beta+values[-2]))
    return tuple(values)


@dataclass(frozen=True)
class Arc:
    """One legal contiguous run [first,stop), its page area, and price correction."""
    stop: int
    area: int
    correction: int


class Prices:
    def __init__(self, potential, staged):
        self.f = tuple(potential)
        require(len(self.f) >= 2 and all(type(x) is int for x in self.f),
                "noninteger potential")
        self.budget = len(self.f)-1
        self.staged = staged
        self._prices = {}

    def transition(self, change, minimum):
        """Tightest position-independent fee for this signed step and required vacancy."""
        key = change, minimum
        if key not in self._prices:
            left = max(0, minimum, change)
            right = min(self.budget, self.budget+change)
            if left > right:
                return None
            self._prices[key] = min(d+self.f[d-change]-self.f[d] for d in range(left, right+1))
        return self._prices[key]

    def close(self, held, after):
        """Singletons write directly. A staged close briefly needs the final growth."""
        return self.transition(-held, after-held if self.staged and held else 0)

    def arcs(self, trace, first):
        area = fees = body = held = 0
        previous = -1
        for j in range(first, len(trace.arrival)):
            now = trace.arrival[j]
            if now < previous:
                break
            area += held*(now-previous)
            previous = now
            width = trace.sizes[j]-ENTRY
            require(width >= 1, "nonpositive payload")
            body += width
            after = pages(body)+pages((j-first+1)*ENTRY)
            fee = self.close(held, after)
            if fee is not None:
                yield Arc(j+1, area, fees+fee)
            if after > self.budget:
                break
            delta = after-held
            fees += self.transition(delta, delta)
            held = after

    def lower(self, trace, ticket):
        """A positive ticket prices one output pair. A singleton is always available."""
        require(type(ticket) is int and ticket > 0, "invalid pair price")
        n = len(trace.sizes)
        best = [None]*(n+1)
        minimum = [n+1]*(n+1)
        best[0] = minimum[0] = 0
        for start in range(n):
            for arc in self.arcs(trace, start):
                minimum[arc.stop] = min(minimum[arc.stop], minimum[start]+1)
                cost = best[start]+ticket+arc.area+arc.correction
                if best[arc.stop] is None or best[arc.stop] > cost:
                    best[arc.stop] = cost
        # An uninformative ticket can leave more slack than all singleton costs.
        return max(minimum[n], -(-(best[n]-n*self.budget)//ticket))
