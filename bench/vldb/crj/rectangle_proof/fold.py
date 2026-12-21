"""Audit monotone first-label proofs across packed rank changes and suffix queries."""
from collections import Counter, defaultdict


PLANS = ("cache", "branch", "fold")
_SENTINEL = 1 << 31


def _capacity(n, minimum):
    return max(minimum, 1 << (n - 1).bit_length()) if n else 0


def _bytes(records):
    return 16 * _capacity(records, 4) + 4 * _capacity((4 * records + 2) // 3, 8)


def _bit(rank):
    return 1 << (rank - 1) if 1 <= rank <= 31 else _SENTINEL


class Masks:
    """Owner indices may be assigned once. Deletion and reverse facts are permanent."""

    def __init__(self, n, policy, *, stop_after=None):
        if n < 0 or policy not in PLANS:
            raise ValueError("invalid roster or policy")
        self.n = n
        self._plan = policy
        self._limit = stop_after
        self._owners = [0] * n
        self._height = max(0, n - 1).bit_length()
        self._width = 1 << self._height
        self._global = [0] * (self._width * 2)
        self._global[self._width:self._width + n] = [_SENTINEL] * n
        for node in range(self._width - 1, 0, -1):
            self._global[node] = self._global[node * 2] | self._global[node * 2 + 1]
        self._marks = defaultdict(set)
        self._rules = {}
        self._work = Counter(queries=0, nodes=0, probes=0, local=0, reuses=0, fills=0, bits=0,
                             cleared=0, live=0, high=0, compactions=0)
        self._limited = False
        self.stopped_at = None

    def change(self, j, rank):
        if not 0 <= j < self.n or self._owners[j] is None:
            raise ValueError("retired or absent column")
        if rank is not None and (rank < 1 or self._owners[j]):
            raise ValueError("permanent ownership required")
        self._owners[j] = rank
        k = j + self._width
        self._global[k] = _bit(rank) if rank is not None else 0
        while k > 1:
            k //= 2
            combined = self._global[2 * k] | self._global[2 * k + 1]
            if combined == self._global[k]:
                break
            self._global[k] = combined

    def mark(self, j, label):
        if not 0 <= j < self.n:
            raise IndexError(j)
        self._marks[label].add(j)

    def _learn(self, label, node, fresh):
        if self._limited:
            return
        work = self._work
        if work["fills"] == self._limit:
            self._limited = True
            self.stopped_at = work["queries"]
            return
        if len(self._rules) >= 16 and len(self._rules) >= 2 * work["live"]:
            self._rules = {key: bits for key, bits in self._rules.items() if bits}
            work["compactions"] += 1
        old = self._rules.get((label, node), 0)
        if old & fresh or not fresh:
            raise ArithmeticError("non-increasing effective proof")
        self._rules[label, node] = old | fresh
        work.update(live=int(not old), fills=1, bits=fresh.bit_count())
        if self._plan == "fold":
            for child in (2 * node, 2 * node + 1):
                below = self._rules.get((label, child), 0)
                if below & fresh:
                    self._rules[label, child] = below & ~fresh
                    work["cleared"] += (below & fresh).bit_count()
                    work["live"] -= int(not (below & ~fresh))
        work["high"] = max(work["high"], work["live"])

    def successor(self, start, label, reached):
        """A high rank shares the always-exposed sentinel until the caller checks it."""
        if not 0 <= start <= self.n:
            raise IndexError(start)
        if start == self.n:
            return start
        allowed = 0
        for rank in reached:
            allowed |= _bit(rank) & ~_SENTINEL
        marked = self._marks.get(label, ())
        work = self._work
        work["queries"] += 1

        def visit(node, lo, hi, ancestor):
            work["nodes"] += 1
            unresolved = self._global[node] & ~allowed
            if not unresolved:
                return self.n, False
            proof = ancestor | self._rules.get((label, node), 0)
            fresh = unresolved & ~proof
            if not fresh:
                work["reuses"] += 1
                return self.n, False
            if hi == lo + 1:
                work["probes"] += 1
                if lo in marked:
                    work["local"] += 1
                    return self.n, True
                return lo, False
            middle = (lo + hi) // 2
            both = start < middle
            for child, begin, end in ((2 * node, lo, middle), (2 * node + 1, middle, hi)):
                if end <= start:
                    continue
                pos, inspected = visit(child, begin, end, proof)
                if pos < self.n:
                    return pos, False
                both &= inspected
            if start <= lo and (both or self._plan != "branch"):
                self._learn(label, node, fresh)
            return self.n, True

        return visit(1, 0, self._width, 0)[0]

    def counters(self):
        values = dict(self._work)
        values.update(records=len(self._rules), bytes=_bytes(len(self._rules)), limited=self._limited)
        return values

    def validate(self):
        """Check every retained rule against the underlying uncompressed leaves."""
        stats = self.counters()
        count = sum(map(len, self._marks.values()))
        bits = sum(rule.bit_count() for rule in self._rules.values())
        if bits != stats["bits"] - stats["cleared"]:
            raise ArithmeticError("lost live bits")
        if sum(map(bool, self._rules.values())) != stats["live"]:
            raise ArithmeticError("lost live rules")
        if stats["bits"] > 2 * count * self._height:
            raise ArithmeticError("too many lifetime proofs")
        if self._plan == "fold" and max(bits, stats["high"]) > 2 * count:
            raise ArithmeticError("too many folded proofs")
        if self._plan == "branch" and stats["high"] > count:
            raise ArithmeticError("too many branching nodes")
        if not self._limited and self._plan != "branch":
            if stats["nodes"] > stats["queries"] * (1 + 4 * self._height) + 2 * stats["fills"]:
                raise ArithmeticError("unpriced node visits")
        for (label, node), hidden in self._rules.items():
            width = self._width >> (node.bit_length() - 1)
            left = node * width - self._width
            for j in range(left, min(self.n, left + width)):
                if self._global[j + self._width] & hidden and j not in self._marks[label]:
                    raise ArithmeticError("a stored proof hides a visible leaf")
