"""Consecutive-batch tariff, replayed from the public event stream."""

from collections import Counter, defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class Visit:
    column: str
    requested: int
    incoming: tuple  # (stay ID, physical word bit), in local subset order

    def options(self):
        for mask in range(1 << len(self.incoming)):
            chosen = [e for i, e in enumerate(self.incoming) if mask >> i & 1]
            yield sum(bit for _, bit in chosen), tuple(src for src, _ in chosen)


class Trace:
    def __init__(self, events, lengths):
        assert events and all(type(c) is str and c for c in events)
        assert all(type(n) is int and 1 <= n <= 512 for n in lengths)
        assert sum(lengths) == 65 * len(events)
        self.width = len(set(events))
        self.batches = []
        self.requests = []
        self.previous = {}
        self.stays = {}
        self.columns = defaultdict(set)
        self.visits = []
        last = {}
        offset = 0
        for t, n in enumerate(lengths):
            words = {}
            for i in range(offset, offset + n):
                event, row = divmod(i, 65)
                words[events[event], 1 if row < 64 else 2] = None
            offset += n
            count = Counter(bit for _, bit in words)
            assert 2 * max(count.values()) <= self.width + 1
            asked, incoming = Counter(), defaultdict(list)
            begin = len(self.requests)
            for key in words:
                c, bit = key
                dest = len(self.requests)
                self.requests.append((c, bit, t))
                asked[c] += bit
                if key in last:
                    src = last[key]
                    self.previous[dest] = src
                    self.stays[src] = (self.requests[src][2], t)
                    self.columns[c].add(src)
                    incoming[c].append((src, bit))
                last[key] = dest
            self.batches.append(range(begin, len(self.requests)))
            self.visits.extend(
                Visit(c, bits, tuple(incoming[c])) for c, bits in asked.items()
            )

    def connected(self):
        neighbors = [set() for _ in self.batches]
        for a, b in self.stays.values():
            neighbors[a].add(b)
            neighbors[b].add(a)
        seen, stack = {0}, [0]
        while stack:
            for t in neighbors[stack.pop()]:
                if t not in seen:
                    seen.add(t)
                    stack.append(t)
        return len(seen) == len(neighbors)

    def bill(self, plan):
        """Enumerate full-row purchases explicitly, including possible ties."""
        cost = 0
        for batch in self.batches:
            missed = []
            for i in batch:
                if self.previous.get(i) not in plan:
                    cost += int(i in plan)
                    c, bit, _ = self.requests[i]
                    missed.append((c, bit))
            offers = []
            for mask in range(4):
                counts = Counter(c for c, b in missed if not b & mask)
                offers.append(
                    mask.bit_count() * (self.width + 1)
                    + sum(min(2 * n, 3) for n in counts.values())
                )
            cost += min(offers)
        return cost

    def loads(self, plan):
        active = [0] * len(self.batches)
        for i in plan:
            a, b = self.stays[i]
            active[a] += 1
            active[b] -= 1
        for i in range(1, len(active)):
            active[i] += active[i - 1]
        assert active[-1] == 0
        return active[:-1]

    def marginals(self, plans):
        return {
            c: Counter(frozenset(s & ids) for s in plans)
            for c, ids in self.columns.items()
        }

    def projected(self, plans, u, v):
        groups = []
        for g in self.visits:
            prices = []
            for _, ids in g.options():
                prices.append(tuple(sum(self.spans(i, t) for i in ids) for t in (u, v)))
            if not any(x + y for x, y in prices):
                continue
            masses = [0] * len(prices)
            for plan in plans:
                slot = sum(1 << j for j, (i, _) in enumerate(g.incoming) if i in plan)
                masses[slot] += 1
            groups.append((prices, masses))
        return groups

    def spans(self, i, t):
        a, b = self.stays[i]
        return a <= t < b


VERTICES = ((2, 0), (0, 2), (2, 2), (2, 1), (2, 3))


def fixed(groups, k, scale, a, b, d=4):
    """D times the largest signed violation given prices (a/d,b/d) and total mass D."""
    q, r = divmod(k * (a + b), d)
    scores = {r: -scale * q}
    for prices, masses in groups:
        w = [a * x + b * y for x, y in prices]
        after = {}
        for shift in {(-v) % d for v in w}:
            gain = sum(p * ((v + shift) // d) for p, v in zip(masses, w, strict=True))
            for old, value in scores.items():
                q, r = divmod(old + shift, d)
                new = value + gain - scale * q
                if r not in after or new > after[r]:
                    after[r] = new
        scores = after
    return max(scores.values())


def best(groups, k, scale, a, b, d=4):
    return max(0, fixed(groups, k, scale, a, b, d))
