"""Rebuild the history and replay a feasible schedule without the lower bound."""

from collections import Counter
from itertools import product


def decode(r):
    """Return the height, width and one edition of distinct, ordered demands."""
    n, w = r["rows"], r["width"]
    seq, counts = r["events"], r["sizes"]
    assert type(n) is int and 1 <= n <= 128 and type(w) is int and w > 0
    assert set(seq) == set(range(w)) and all(type(c) is int for c in seq)
    assert all(type(x) is int and 1 <= x <= 512 for x in counts)
    assert sum(counts) == n * len(seq)
    raw = (col + w * (row // 64) for col in seq for row in range(n))
    edition = [tuple(dict.fromkeys(next(raw) for _ in range(b))) for b in counts]
    assert next(raw, None) is None
    return (n + 63) // 64, w, edition


def selection(ids, n):
    assert type(ids) is list and all(type(i) is int and 0 <= i < n for i in ids)
    assert ids == sorted(set(ids))
    return frozenset(ids)


class Problem:
    """Each legal stay is identified by its destination ordinal."""

    def __init__(self, height, width, edition, dirty, slots=64):
        assert height in [1, 2] and width > 0 and len(edition) > 0
        assert slots >= 0
        self.h, self.w, self.slots = height, width, slots
        self.switch = len(edition)
        self.dirty = selection(dirty, height * width)
        self.items = []
        self.batches = []
        self.before = {}
        self.after = {}
        self.taxed = set()
        self.cohorts = [dict() for _ in range(width)]
        self.rows = []
        last = {}
        for t, keys in enumerate(edition * 2):
            assert len(keys) == len(set(keys))
            assert all(type(k) is int and 0 <= k < height * width for k in keys)
            at = []
            freq = Counter()
            for k in keys:
                dest = len(self.items)
                src = last.get(k)
                if src is not None:
                    crosses = self.items[src][0] < self.switch <= t
                    if not (crosses and k in self.dirty):
                        self.before[dest] = src
                        self.after[src] = dest
                        if crosses:
                            self.taxed.add(dest)
                at.append(dest)
                self.items.append((t, k))
                last[k] = dest
                b, col = divmod(k, width)
                self.cohorts[col].setdefault(t, dict())[b] = dest
                freq[b] += 1
            self.batches.append(at)
            for b, size in freq.items():
                if 2 * size > width + 1:
                    self.rows.append((t, b))

    def span(self, dest):
        return range(self.items[self.before[dest]][0], self.items[dest][0])

    def prices(self, pairs):
        vec = [0] * len(self.batches)
        index = -1
        for t, value in pairs:
            assert type(t) is type(value) is int
            assert index < t < len(vec) and value > 0
            vec[t] = value
            index = t
        return vec

    def pay(self, missing):
        # Independent primal service by enumerating all rows, including dominated ones.
        options = []
        for buy in product([False, True], repeat=self.h):
            cols = Counter(key % self.w for key in missing if not buy[key // self.w])
            direct = sum(min(2 * n, self.h + 1) for n in cols.values())
            options.append(direct + sum(buy) * (self.w + 1))
        return min(options)

    def primal(self, keep):
        starts = selection(keep, len(self.items))
        assert starts <= self.after.keys()
        hits = {self.after[j] for j in starts}
        resident = set()
        peak = service = 0
        for t, batch in enumerate(self.batches):
            if t == self.switch:
                assert resident == self.taxed & hits
            missing = []
            for j in batch:
                if j not in hits:
                    missing.append(self.items[j][1])
                else:
                    resident.remove(j)
            service += self.pay(missing)
            resident.update(self.after[j] for j in batch if j in starts)
            assert len(resident) <= self.slots
            assert len({self.items[j][1] for j in resident}) == len(resident)
            peak = max(peak, len(resident))
        assert not resident
        writes = len(starts - hits)
        validation = len(self.taxed & hits)
        return dict(
            service=service,
            peak=peak,
            writes=writes,
            validation=validation,
            cost=service + writes + validation,
            hits=len(hits),
        )
