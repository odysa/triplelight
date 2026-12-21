"""Independent scalar reconstruction of direct and grouped suffix controls."""

from collections import Counter, defaultdict
from functools import cache

from contact_demo import require
from contact_memory_model import Receipts, Tape, prove

PLANS = ("trim", "saturate", "points", "labels", "mixed")
CASES = {"sparse": (4, 9, 127), "dense": (5, 17, 127), "replace": (2,), "expired": (3,)}


def graph(name, n):
    if name == "sparse":
        require(n >= 4, "invalid sparse width")
        left = list(range(2, n + 2))
        right = list(range(4 * n + 4, 5 * n + 4))
        x = n + 2
        edges = [(2, d) for d in range(n + 3, 4 * n + 4)]
        edges.extend((s, x) for s in left[1:-1])
        edges.extend((u, t) for u in (1, left[-1], x, n + 6) for t in right)
    elif name == "dense":
        require(n >= 5 and n % 2 == 1, "invalid dense width")
        left = list(range(1, n + 1))
        x = n + 1
        padding = list(range(n + 2, n + n // 2 + 1))
        clique = list(range(n + n // 2 + 1, 2 * n + n // 2 + 1))
        right = list(range(2 * n + n // 2 + 1, 3 * n + n // 2 + 1))
        edges = [(1, d) for d in clique] + [(u, v) for u in clique for v in clique]
        edges.extend((s, x) for s in left[2::2])
        predecessors = left[1::2] + [x] + padding + [clique[-1]]
        edges.extend((u, t) for u in predecessors for t in right)
    elif name == "replace":
        left, right = [1, 2], [6, 7]
        edges = [(1, 5), (5, 6), (2, 4), (4, 6), (3, 6)] + [(k, k - 1) for k in range(8, 13)]
    elif name == "expired":
        left, right = [1, 2, 4], [8, 9, 10]
        edges = [(3, 8), (4, 8), (4, 5), (2, 5), (1, 6), (6, 8)]
    else:
        raise ValueError("missing family")
    return left, right, edges


def optimum(name, n):
    if name == "sparse":
        return 5 * n + 2
    if name == "dense":
        return n * n + n + n // 2
    return {"expired": 9, "replace": 10}[name]


def calls(name, n):
    if name == "sparse":
        return [n * n - 1, n * n - n, n * n - n, n * n - n + 1, n]
    if name == "dense":
        before = n * n - n - n // 2 + 1
        return [before, before, before, n * n - 3 * n + 3, n]
    return {"expired": [3, 2, 2, 3, 2], "replace": [4, 4, 4, 3, 3]}[name]


class Suffix:
    """Keep explicit groups and also check each decision by a full suffix scan."""

    def __init__(self, rows, policy, stats):
        self.policy = policy
        self.cursor = defaultdict(int)
        self.stats = stats
        self.rows = rows
        self.groups = []
        labels = defaultdict(list)
        for i in reversed(range(len(rows))):
            if policy == "saturate":
                labels[i].append(i)
            elif rows[i].first:
                labels[rows[i].first].append(i)
        for indices in labels.values():
            begin = len(self.groups)
            end = begin + len(indices)
            self.groups.extend((i, begin, end) for i in indices)
        if policy in ("points", "labels", "mixed"):
            stats["saturation_opened"] = len(self.groups)

    def covered(self, start, column):
        if start == len(self.rows) or self.policy == "trim":
            return False
        t = column.root
        arrived = column.discovered
        direct = self.policy != "labels"
        labels = self.policy in ("labels", "mixed")

        def proven(row):
            if not row.first and self.policy != "saturate":
                return True
            return (direct and row.root in arrived) or (
                labels and (row.first == t or row.first in arrived)
            )

        eligible = all(proven(row) for row in self.rows[start:])
        j = self.cursor[t]
        while j < len(self.groups):
            index, begin, end = self.groups[j]
            row = self.rows[index]
            if index < start:
                if j == begin:
                    j = len(self.groups)
                else:
                    self.stats["saturation_expired"] += 1
                    j = end
            elif labels and (row.first == t or row.first in arrived):
                self.stats["saturation_labels"] += 1
                j = end
            elif direct and row.root in arrived:
                self.stats["saturation_hits"] += 1
                j += 1
            else:
                self.stats["saturation_misses"] += 1
                break
        self.cursor[t] = j
        require(
            eligible == (j == len(self.groups)), "suffix decision differs from actual witnesses"
        )
        if eligible:
            self.stats["saturation_columns"] += 1
        return eligible


@cache
def replay(name, n, column, plan, cut=None):
    """Reconstruct paid tape and visited cell order with literal private BFS."""
    left, right, edges = graph(name, n)
    if column:
        left, right, edges = right, left, [(v, u) for u, v in edges]
    fwd, rev = defaultdict(list), defaultdict(list)
    for a, b in sorted(set(edges)):
        fwd[a].append(b)
        rev[b].append(a)
    receipt = Receipts()
    stats = Counter()
    rows = [Tape(k, fwd) for k in left]
    cols = [Tape(k, rev) for k in right]
    groups = defaultdict(list)

    def record():
        paid, demand, events = receipt.digests()
        return dict(paid_sha256=paid, demand_sha256=demand, events=events), stats

    for row, col in zip(rows, cols, strict=True):
        receipt.round += 1
        pair = row.root, col.root
        row.advance(receipt, pair, False)
        col.advance(receipt, pair, True)
        if col.first:
            groups[col.first].append(col)
    tracker = Suffix(rows, plan, stats)
    active = set(right)
    paid_to = defaultdict(set)
    live = sum(len(c.discovered) for c in cols)
    stats["peak_reverse"] = live
    for i, row in enumerate(rows):
        if not row.first:
            continue
        for label, block in groups.items():
            if label in (row.root, row.first) or row.exhausted:
                continue
            for col in block:
                t = col.root
                if t not in active or t == row.first:
                    continue
                pair = row.root, t
                receipt.cell(pair)
                before = len(col.discovered)
                while not (verdict := prove(row, col)):
                    receipt.round += 1
                    for cursor, reverse in ((col, True), (row, False)):
                        if receipt.count == cut:
                            return record()
                        cursor.advance(receipt, pair, reverse)
                receipt.verdict(verdict)
                stats["pairs"] += 1
                stats["contact_negative_pairs"] += verdict == "exhaust"
                live += len(col.discovered) - before
                stats["peak_reverse"] = max(stats["peak_reverse"], live)
                if col.exhausted or tracker.covered(i + 1, col):
                    stats["contact_closed_columns"] += 1
                    active.remove(t)
                    live -= len(col.discovered)
                    for later in rows[i + 1 :]:
                        if not later.first:
                            continue
                        if col.exhausted and later.root not in col.discovered:
                            continue
                        if not col.exhausted and plan != "saturate":
                            stats["saturation_prepaid"] += 1
                        require(t not in paid_to[later.root], "duplicate future claim")
                        paid_to[later.root].add(t)
                        stats["contact_future_pairs"] += 1
                if row.exhausted:
                    stats["contact_closed_rows"] += 1
                    stats["contact_replaced_pairs"] += len(paid_to[row.root])
                    stats["contact_forward_pairs"] += len(row.discovered.intersection(right))
                    break
    require(cut is None, "recorded refusal not reached")
    return record()
