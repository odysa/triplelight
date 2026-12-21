"""Post hoc replacement model for the two-call overlap study. Keep the forecast unchanged."""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, deque
import json
from pathlib import Path

from overlap_graph import Layout, registration
from overlap_price import predict
from overlap_release import phases
from role_checks import require
from role_ledger import GROUP, gross
from role_release import read


class Cache:
    """Single POS instance, fixed epoch, one thread, no unrelated probes."""
    def __init__(self, budget, sizes):
        self.sizes = sizes
        self.memo = []
        self.limit = ((budget << 20) // 7 - gross(budget, "pos")) // GROUP
        self.clocks = [deque() for _ in range(16)]
        self.reference = {}
        self.counters = Counter()

    def promote(self, rank):
        if rank not in self.memo:
            return False
        i = self.memo.index(rank)
        self.memo[0], self.memo[i] = rank, self.memo[0]
        return True

    def request(self, rank):
        if self.promote(rank):
            return
        self.memo = [rank] + self.memo[:7]
        if rank in self.reference:
            self.reference[rank] = True
            self.counters["hits"] += 1
            return
        queue = self.clocks[rank % 16]
        while len(queue) >= self.limit:
            old = queue.popleft()
            if self.reference[old]:
                self.reference[old] = False
                queue.append(old)
            else:
                del self.reference[old]
                self.counters["evictions"] += 1
        queue.append(rank)
        self.reference[rank] = True
        self.counters.update(dict(misses=1, bytes=self.sizes[rank], reads=1))

    def range(self, side, start, end):
        if start < side.rows:
            self.request(start // 256)
            if end < side.rows and start // 256 != end // 256:
                self.request(end // 256)

    def scalar(self, driver, targets):
        for position, key in enumerate(driver.values, driver.start):
            self.request(position // 256)
            for side in targets:
                lo = bisect_left(side.values, key)
                hi = bisect_right(side.values, key)
                self.range(side, side.start + lo, side.start + hi)
                if lo == hi:
                    break
        if driver.end < driver.rows:
            self.request(driver.end // 256)

    def query(self, sides, arm, prediction):
        self.counters.clear()
        for _ in range(1 if arm == "cursor" else 2):
            for side in sides:
                self.range(side, side.start, side.end)
        if prediction["trace"]:
            for side in sides:
                for rank in (side.start, side.end - 1):
                    if rank + 1 < side.rows and (rank + 1) % 256:
                        self.promote(rank // 256)
        if prediction["packed"]:
            # No regular reads in this branch. At most six decoded
            # discovery blocks fit the memo for both invocations.
            self.counters.update(bytes=prediction["payload"], reads=prediction["calls"])
        else:
            if arm != "cursor":
                for side in sides:
                    self.range(side, side.start, side.end)
                    if len(side.values) < 512:
                        break
                    self.request(side.start // 256)
                    self.request((side.end - 1) // 256)
            self.scalar(sides[0], sides[1:])
        return self.counters.copy()


def replay(study):
    plan = registration()
    require(plan == study["registration"], "wrong panel")
    graph = Layout(study["setup"]["snapshot"])
    discrepancies = []
    eviction_queries = set()
    checks = 0
    for sample, key in zip(study["samples"], plan["assignments"], strict=True):
        require(sample["assignment"] == key, "wrong schedule")
        if sample["status"] != "ok":
            continue
        row, budget, arm = key
        names = plan["queries"][row]["names"]
        sides = [graph.lists[k] for k in names]
        prediction = predict(graph, names, budget, arm)
        cache = Cache(budget, graph.sizes)
        for reply, _ in phases(sample, budget):
            counts = cache.query(sides, arm, prediction)
            checks += 1
            if counts["evictions"]:
                eviction_queries.add(row)
            delta = {k: [counts[k], reply[k]] for k in ("bytes", "reads", "misses", "hits", "evictions")
                     if counts[k] != reply[k]}
            if delta:
                discrepancies.append([key, reply["repeat"], delta])
    return dict(post_hoc=True, observations=checks, eviction_queries=sorted(eviction_queries),
                differences=discrepancies)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(read(args.receipt)), sort_keys=True, indent=2))
