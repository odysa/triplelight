"""Value of revision knowledge. No optimization or result values are needed."""

from collections import defaultdict
from itertools import accumulate

from certificates import Instance
from controls import service


class Boundary:
    """Evaluate the cost of giving the comparator a chance to cross one update."""

    def __init__(self, sub, certificate, cost, slots=64):
        one = Instance(sub, slots=slots)
        self.sub = sub
        self.slots = slots
        self.cost = cost
        self.original = certificate
        self.lb = one.bound(certificate, {})
        assert -(-self.lb // 8) == cost
        self.gap = (cost * 8 - self.lb) * 2
        length = len(one.batches)
        tags = list(bytes.fromhex(certificate["labels"]))
        self.one = one
        self.tags = tags
        rent = [p // 9 for p in tags]
        write = [p % 9 for p in tags]
        cuts = dict(certificate["cuts"])
        assert not cuts.get(length - 1, 0)
        self.cuts = cuts
        prices = list(accumulate((cuts.get(t, 0) for t in range(length)), initial=0))
        previous = {j: i for i, (j, _) in one.intervals.items()}
        self.first = {}
        self.last = {}
        for j, (_, key) in enumerate(one.events):
            self.first.setdefault(key, j)
            self.last[key] = j
        self.repeated = {k for k, first in self.first.items() if first != self.last[k]}
        self.discount = {}
        self.spare = {}
        for key, last in self.last.items():
            first = self.first[key]
            start, end = one.events[last][0], one.events[first][0]
            assert write[last] == 0
            spare = 8
            if last in previous:
                j = previous[last]
                left = one.events[j][0]
                before = write[j] - rent[last] + prices[start] - prices[left]
                spare = min(8, max(0, before))
            self.spare[key] = spare
            overlap = prices[-1] - prices[start] + prices[end]
            benefit = rent[first] + write[first] - 8 - spare - overlap
            self.discount[key] = max(0, benefit)
            assert 0 <= self.discount[key] <= 16
            if key not in self.repeated:
                assert self.discount[key] == 0

    def estimate(self, dirty):
        """Best crossing opportunities pay for at most K slots at the boundary."""
        clean = self.last.keys() - dirty
        candidates = sorted((self.discount[k] for k in clean), reverse=True)
        cuts = sorted(candidates[: self.slots])
        dual = (sum(cuts) + self.gap) // 8
        grouped = defaultdict(list)
        for key in clean & self.repeated:
            grouped[self.one.events[self.first[key]][0]].append(key)
        cover = sum(service(keys, self.sub.height, self.sub.width) for keys in grouped.values())
        previous = min(2 * self.slots, (2 * self.cost) // 3, cover)
        return dict(prior=previous, cover=cover, pressure=dual, best=min(previous, dual))

    def check(self, dirty):
        """Materialize a legitimate two-edition dual witness from single-edition labels."""
        problem = Instance(self.sub, dirty, self.slots)
        full = self.tags * 2
        clean = self.last.keys() - dirty
        for key in clean:
            full[self.last[key]] += self.spare[key]
        m = len(self.one.batches)
        z = self.cuts.copy()
        for j, cost in self.cuts.items():
            z[j + m] = cost
        candidates = sorted((self.discount[k] for k in clean), reverse=True)
        if len(candidates) > self.slots and candidates[self.slots]:
            z[m - 1] = candidates[self.slots]
        proof = dict(cuts=[[i, x] for i, x in sorted(z.items())], labels=bytes(full).hex())
        scaled = problem.bound(proof, {})
        assert scaled == 2 * self.lb - sum(candidates[: self.slots])
        prediction = self.estimate(dirty)
        assert 2 * self.cost + ((-scaled) // 8) == prediction["pressure"]
        return prediction
