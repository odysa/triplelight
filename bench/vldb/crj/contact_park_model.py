"""Full-grid oracle for live, suspended and prepaid cells under positive closure."""

from collections import Counter, defaultdict
from functools import cache

from contact_demo import require
from contact_memory_model import Receipts, Tape, prove
from contact_mixed_model import Suffix

PLANS = ("mixed", "park")
CASES = {
    "expire": (4,),
    "release": (4,),
    "missing": (7, 127),
    "deep": (7, 127),
    "alias": (7, 127),
    "alias-deep": (7, 127),
    "braid": (12, 120),
    "cross": (8, 120),
    "cross-deep": (8, 120),
}


def graph(name, n):
    """IDs, posting order and weights are deterministic, independent of the Rust tests."""
    require(name in CASES, "unknown shape")
    if name == "expire":
        return (
            [1, 2, 3, 4],
            [8, 9, 10, 11],
            [(1, 5), (5, 8), (2, 6), (6, 8), (3, 7), (4, 6), (4, 8)],
        )
    if name == "release":
        return (
            [2, 3, 4, 5],
            [9, 10, 11, 12],
            [(2, 6), (6, 9), (3, 8), (4, 8), (5, 7), (1, 9), (7, 9), (8, 9)],
        )
    if name == "braid":
        require(n >= 12 and n % 12 == 0, "incomplete braid")
        left = list(range(4, n + 4))
        right = list(range(10 * n, 11 * n))
        x, y, z, q, r = range(n + 4, n + 9)
        edges = [(4, v) for v in range(n + 9, 5 * n + 10)]
        edges.extend((s, x) for s in left[1:-2])
        edges.extend([(left[-2], y), (left[-1], z), (y, x), (z, x)])
        for j, t in enumerate(right):
            middle = [(y, q), (q, r), (y, q), (y, z)][(j // 3) % 4]
            edges.extend((u, t) for u in (1 + j % 3, x, *middle, n + 13))
    else:
        shared = name.startswith("alias")
        require(n >= (6 if shared else 4), "too few rows")
        left = list(range(1, n + 1)) if shared else list(range(2, n + 2))
        right = list(range(4 * n + 4, 5 * n + 4))
        x, y, d = (n - 1, n + 1, n + 4) if shared else (n + 3, n + 2, n + 6)
        edges = [(left[0], v) for v in range(d - 2, d + 2 * n - 1)]
        edges.extend((s, x) for s in left[1:-1])
        edges.append((left[-1], y))
        if name.endswith("deep"):
            edges.append((y, x))
        for j, t in enumerate(right):
            p = 2 + j % 3 if shared else 1
            if name.startswith("cross"):
                require(n >= 8 and n % 4 == 0, "shape requires four complete buckets")
                p = [1, 3, left[-1], y][j % 4]
            edges.extend((u, t) for u in (p, x, d))
    return left, right, edges


def count(name, n):
    if name in ("expire", "release"):
        return 4 if name == "expire" else 7
    active = n - int(name in ("alias", "missing", "cross"))
    mass = sum(1 + i % 3 for i in range(active)) * sum(1 + j % 5 for j in range(n))
    if name == "cross":
        mass += (1 + active % 3) * sum(1 + j % 5 for j in range(n) if j % 4 >= 2)
    return mass


def optimum(name, n):
    if name in ("expire", "release"):
        return 11
    if name == "braid":
        return 6 * n + 8
    if name == "cross":
        return 5 * n + 4
    if name == "cross-deep":
        return 4 * n + n // 4 + 4
    return 4 * n + (3 if name.startswith("alias") else 4)


def formula(name, n, park):
    """Events and explicit visits in the ordinary row sweep."""
    if name in ("expire", "release"):
        return (16, 3) if name == "expire" else (14, 2)
    if name == "braid":
        unserved = n + (n - 1) * 3 * n // 4
        saved = n * (n - 2) // 2 if park else 0
        return 10 * n + 8, unserved - saved
    positive = name.endswith("deep")
    if name.startswith("cross"):
        a = n // 4
        calls = n + (0 if park else 2 * a * (n - 2) - a) + (2 * a if positive else 1)
        return (6 * n + 2 * a + 4 if positive else 8 * n + 4), calls
    if park:
        calls = 2 * n if positive else n + 1
    else:
        calls = n * n - (0 if positive else n - 1)
        if name.startswith("alias"):
            calls -= n
    return 6 * n + 4, calls


def covered(row, col):
    return row.root in col.discovered or row.first == col.root or row.first in col.discovered


class Inspect(Suffix):
    """Count cursor steps. Validate each decision by scanning every remaining row."""

    def __init__(self, rows, policy, stats):
        super().__init__(rows, "mixed", stats)
        self.policy = policy
        self.holes = {}

    def scan(self, start, col):
        active = [k for k in range(start, len(self.rows)) if self.rows[k].first]
        missing = [k for k in active if not covered(self.rows[k], col)]
        expected = missing[:1] if len(missing) == 1 and len(active) > 1 else []
        t = col.root
        skipped = self.holes.get(t)
        if skipped is not None:
            if skipped < start:
                self.stats["park_expired"] += 1
                skipped = None
            elif covered(self.rows[skipped], col):
                self.stats["park_released"] += 1
                skipped = None
        j = self.cursor[t]
        while j < len(self.groups):
            k, begin, end = self.groups[j]
            row = self.rows[k]
            if k < start:
                if j == begin:
                    j = len(self.groups)
                else:
                    self.stats["saturation_expired"] += 1
                    j = end
            elif row.first == t or row.first in col.discovered:
                self.stats["saturation_labels"] += 1
                j = end
            elif row.root in col.discovered:
                self.stats["saturation_hits"] += 1
                j += 1
            elif self.policy == "park" and skipped is None:
                self.stats["park_tentative"] += 1
                skipped = k
                j += 1
            else:
                break
        self.holes[t] = skipped
        self.cursor[t] = j
        end = j == len(self.groups)
        require((end and skipped is None) == (not missing), "incorrect full suffix")
        if self.policy == "park":
            actual = [skipped] if end and skipped is not None and len(active) > 1 else []
            require(actual == expected, "incorrect exception")
            if expected:
                self.stats["park_count"] += 1
                return True, expected[0]
        if not missing:
            self.stats["saturation_columns"] += 1
            return True, None
        self.stats["saturation_misses"] += 1
        return False, None


@cache
def replay(name, n, column, policy, cut=None):
    return simulate(name, n, column, policy, cut, Receipts())


def simulate(name, n, column, policy, cut, receipt, *, fixture=None):
    """Walk the entire fixed pair order, without a live list or a queue of jobs."""
    left, right, edges = graph(name, n) if fixture is None else fixture
    if column:
        left, right, edges = right, left, [(v, u) for u, v in edges]
    fwd, rev = defaultdict(list), defaultdict(list)
    for u, v in sorted(set(edges)):
        fwd[u].append(v)
        rev[v].append(u)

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

    tracker = Inspect(rows, policy, stats)
    retired = set()
    due = {}
    prepaid = defaultdict(set)
    live = sum(len(c.discovered) for c in cols)
    stats["peak_reverse"] = live
    for i, row in enumerate(rows):
        if not row.first:
            continue
        for label, block in groups.items():
            for col in block:
                t = col.root
                wake = due.get(t) == i
                if row.exhausted:
                    if wake:
                        stats["park_skipped"] += 1
                        del due[t]
                        live -= len(col.discovered)
                    continue
                bulk = label in (row.first, row.root) or row.first == t
                if wake:
                    require(not bulk and t not in prepaid[i], "prepaid exception")
                elif t in retired or bulk:
                    continue
                pair = row.root, t
                receipt.cell(pair)
                before = len(col.discovered)
                while not (verdict := prove(row, col)):
                    receipt.round += 1
                    for tape, reverse in ((col, True), (row, False)):
                        if receipt.count == cut:
                            return record()
                        tape.advance(receipt, pair, reverse)
                receipt.verdict(verdict)
                stats["pairs"] += 1
                stats["contact_negative_pairs"] += verdict == "exhaust"
                live += len(col.discovered) - before
                stats["peak_reverse"] = max(stats["peak_reverse"], live)
                if wake:
                    del due[t]
                    stats["park_resumed"] += 1
                    stats["park_negative"] += verdict == "exhaust"
                    live -= len(col.discovered)
                else:
                    closed, hole = col.exhausted, None
                    if not closed and i + 1 < n:
                        closed, hole = tracker.scan(i + 1, col)
                    if closed:
                        require(t not in retired, "second retirement")
                        retired.add(t)
                        stats["contact_closed_columns"] += 1
                        if hole is not None:
                            due[t] = hole
                            stats["park_peak"] = max(stats["park_peak"], len(due))
                        else:
                            live -= len(col.discovered)
                        for k in range(i + 1, n):
                            if k == hole or not rows[k].first:
                                continue
                            if col.exhausted and rows[k].root not in col.discovered:
                                continue
                            if not col.exhausted:
                                require(covered(rows[k], col), "unproved advance credit")
                                stats["saturation_prepaid"] += 1
                            require(t not in prepaid[k], "duplicate credit")
                            prepaid[k].add(t)
                            stats["contact_future_pairs"] += 1
                if row.exhausted:
                    stats["contact_closed_rows"] += 1
                    stats["contact_replaced_pairs"] += len(prepaid[i])
                    stats["contact_forward_pairs"] += len(row.discovered.intersection(right))
                    require(prepaid[i] <= row.discovered, "unreachable positive credit")

    require(cut is None and not due, "missing stop or unresolved obligation")
    return record()
