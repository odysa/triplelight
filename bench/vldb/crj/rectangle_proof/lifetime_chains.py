"""Online peak control on a known request DAG with a supplied terminal partition."""
from dataclasses import dataclass

from .lifetime_shared import Allocation, Shared


@dataclass(frozen=True)
class Object:
    """Triggers and owner retirements are event indices in the offline data."""
    size: int
    keep: int
    triggers: tuple
    owners: tuple


def partners(cells):
    """Ordered sparse row/column requests, numbered in row-major order."""
    last = {}
    incoming = []
    for e, (i, j) in enumerate(cells):
        if e and (i, j) <= cells[e-1]:
            raise ValueError("expected strictly increasing cell pairs")
        roles = ((0, i), (1, j))
        incoming.append(tuple(last[k] for k in roles if k in last))
        for k in roles:
            last[k] = e
    return tuple(incoming), last


class Chains:
    """Partition distinct expiry events into ordered chains. Other events may branch."""
    def __init__(self, incoming, parts):
        n = self.count = len(incoming)
        self.parts = parts
        self.terminal = {}
        edges = [[] for _ in incoming]
        for v, prev in enumerate(incoming):
            for u in prev:
                if not 0 <= u < v:
                    raise ValueError("events must be in topological order")
                edges[u].append(v)
        self.ranks = []
        self.queues = []
        reached = [False]*n
        for side, chain in enumerate(parts):
            if not chain:
                raise ValueError("empty terminal chain")
            size = len(chain)
            first = [size]*n
            for j, u in enumerate(chain):
                if u in self.terminal or not 0 <= u < n:
                    raise ValueError("invalid or repeated terminal")
                self.terminal[u] = side, j
                first[u] = j
            for u in reversed(range(n)):
                later = min((first[v] for v in edges[u]), default=size)
                if first[u] < size and later != first[u]+1:
                    raise ValueError("terminal chain fails reachability")
                first[u] = min(first[u], later)
            buckets = [[] for _ in chain]
            for u, j in enumerate(first):
                if j < size:
                    reached[u] = True
                    buckets[j].append(u)
            self.ranks.append(first)
            self.queues.append(tuple(u for run in buckets for u in run))
        if not n or not all(reached):
            raise ValueError("each event must reach a terminal")

    def owners(self, item):
        last = [-1]*len(self.parts)
        for owner in item.owners:
            i, j = self.terminal[owner]
            last[i] = max(last[i], j)
        for e in item.triggers:
            if not 0 <= e < self.count or not any(
                    rank[e] <= j for rank, j in zip(self.ranks, last, strict=True)):
                raise ValueError("trigger may arrive too late")
        return last

    def two(self, objects):
        """Price width two offline. A dummy finish on either axis handles private work."""
        if len(self.parts) != 2:
            raise ValueError("two terminal chains required")
        m, n = map(len, self.parts)
        a, b = self.ranks

        def records():
            for t in objects:
                r, c = self.owners(t)
                visits = tuple((a[e], b[e]) for e in t.triggers)
                yield Allocation(t.size, t.keep, visits, () if r < 0 else (r,),
                                 () if c < 0 else (c,))

        return Shared(m+1, n+1, records())

    def expand(self, word):
        """Turn the padded two-chain release word into one schedule of real event IDs."""
        seen = [False]*self.count
        lead = [0, 0]
        cut = [0, 0]
        for letter in word:
            i = "rc".index(letter)
            if cut[i] == len(self.parts[i]):
                yield from (u for u in range(self.count) if not seen[u])
                return
            q = self.queues[i]
            while lead[i] < len(q) and self.ranks[i][q[lead[i]]] <= cut[i]:
                u = q[lead[i]]
                lead[i] += 1
                if not seen[u]:
                    seen[u] = True
                    yield u
            cut[i] += 1
        if not all(seen):
            raise ValueError("incomplete release word")

    def online(self, commit, quote=None, *, audit=None):
        """Each commit(event, side) returns new cost and (charged side, refund) drops."""
        k = len(self.parts)
        total = [0]*k
        served = [False]*self.count
        cursor = [0]*k
        heads = [-1]*k
        prices = [0]*k
        live = best = 0
        for _ in range(self.count):
            for i, queue in enumerate(self.queues):
                while cursor[i] < len(queue) and served[queue[cursor[i]]]:
                    cursor[i] += 1
                u = queue[cursor[i]] if cursor[i] < len(queue) else -1
                if u != heads[i] and u != -1 and quote is not None:
                    prices[i] = quote(u, i)
                heads[i] = u
            side = min((i for i, u in enumerate(heads) if u != -1),
                       key=lambda i: total[i]+prices[i])
            e = heads[side]
            payment, refunds = commit(e, side)
            total[side] += payment
            live += payment
            best = max(best, live)
            if audit is not None:
                audit(e, side, tuple(heads), tuple(total), live)
            for charged, amount in refunds:
                live -= amount
                total[charged] -= amount
            served[e] = True
        return best
