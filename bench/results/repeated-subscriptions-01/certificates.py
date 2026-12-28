"""Integer lower bounds for batch service plus retention, independent of any solver."""

from collections import defaultdict
from itertools import accumulate


class Instance:
    """A demand position can only feed the next occurrence of the same word."""

    def __init__(self, sub, changed=None, slots=64):
        self.height, self.width = sub.height, sub.width
        self.slots = slots
        batches = sub.demand()
        self.boundary = len(batches)
        self.batches = batches if changed is None else batches + batches
        self.intervals = {}
        self.events = []
        last = {}
        for t, row in enumerate(self.batches):
            assert len(row) == len(set(row))
            for key in row:
                j = len(self.events)
                self.events.append((t, key))
                if key in last:
                    i = last[key]
                    across = self.events[i][0] < self.boundary <= t
                    if not across or key not in changed:
                        self.intervals[i] = (j, int(across))
                last[key] = j

    def bound(self, proof, branch):
        """Prices are in eighths. Minimize the remaining linear term per box."""
        assert set(proof) == {"labels", "cuts"}
        raw = bytes.fromhex(proof["labels"])
        assert len(raw) == len(self.events) and proof["labels"] == raw.hex()
        rent = [v // 9 for v in raw]
        link = [v % 9 for v in raw]
        assert all(n <= 16 for n in rent)
        assert all(not n or i in self.intervals for i, n in enumerate(link))
        capacity = [0] * len(self.batches)
        assert type(proof["cuts"]) is list
        prev = -1
        for t, price in proof["cuts"]:
            assert type(t) is int and prev < t < len(capacity)
            assert type(price) is int and price > 0
            capacity[t] = price
            prev = t
        prefix = list(accumulate(capacity, initial=0))
        value = sum(rent) - self.slots * sum(capacity)

        # Full row or column service can be cheaper than independent access.
        rows, cols = defaultdict(int), defaultdict(int)
        for (t, key), price in zip(self.events, rent, strict=True):
            y, x = divmod(key, self.width)
            rows[t, y] += price
            cols[t, x] += price
        for prices, size in ((rows, self.width), (cols, self.height)):
            value += sum(min(0, 8 * (size + 1) - p) for p in prices.values())

        # A retained interval discharges a rent at its end and can save the
        # next write. It incurs a validation fee only at an edition boundary.
        for start, (end, fee) in self.intervals.items():
            a, b = self.events[start][0], self.events[end][0]
            w = 8 * fee + link[start] - link[end] - rent[end] + prefix[b] - prefix[a]
            value += w * branch[start] if start in branch else min(0, w)
        return value

    def certify(self, record, feasible_cost):
        """Subdivide on an interval only when the root cannot certify the cost."""

        def walk(node, path):
            if "branches" not in node:
                n = self.bound(node, path)
                assert path and -(-n // 8) >= feasible_cost
                return 1, len(path)
            assert set(node) == {"start", "branches"}
            k = node["start"]
            assert type(k) is int and k in self.intervals and k not in path
            assert type(node["branches"]) is list and len(node["branches"]) == 2
            a, b = [walk(child, {**path, k: v}) for v, child in enumerate(node["branches"])]
            return a[0] + b[0], max(a[1], b[1])

        root = self.bound(record["root"], {})
        assert root <= 8 * feasible_cost
        if "partition" in record:
            assert set(record) == {"keep", "root", "partition"}
            leaves, depth = walk(record["partition"], {})
        else:
            assert set(record) == {"keep", "root"}
            assert -(-root // 8) == feasible_cost
            leaves, depth = 1, 0
        return dict(lower_eighths=root, leaves=leaves, depth=depth)
