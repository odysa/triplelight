"""One canonical meeting label per old role and one sorted fallback per strip."""
from functools import partial

from .run_join import _Intervals, _Jump
from .two_ends import _play


class _Buckets:
    def __init__(self, stats):
        self.ranks = {}
        self.keys = []
        self.stats = stats

    def append(self, owner):
        self.stats["unowned"] += owner is None
        self.ranks.setdefault(owner, []).append(len(self.keys))
        self.keys.append(owner)

    def size(self, vertex):
        return len(self.ranks.get(vertex, ()))

    def covers(self, rank, seen):
        return self.keys[rank] in seen

    def complement(self, seen, amount):
        pending = []
        if amount:
            self.stats["buckets"] += len(self.ranks)
            for vertex, ranks in self.ranks.items():
                if vertex not in seen:
                    pending.extend(ranks)
            if len(pending) != amount:
                raise ArithmeticError("inconsistent uncovered count")
            pending.sort(reverse=True)
        return pending


class _Aggregate(_Intervals):
    def __init__(self, width, stats, *, policy, observe, choice, **kwargs):
        self.buckets = self._partitions(choice, stats)
        self.policy, self.observe = policy, observe
        super().__init__(width, stats, **kwargs)

    def _partitions(self, choice, stats):
        if choice not in ("first", "support", "both"):
            raise ValueError("expected a canonical owner choice")
        rules = ("first", "support") if choice == "both" else (choice,)
        return {key: (_Buckets(stats), _Buckets(stats)) for key in rules}

    def _owners(self, side, tape):
        other = self.groups[1-side]
        first = popular = None
        best = 0
        for v in tape.seen:
            self.stats["owner_tests"] += 1
            size = len(other.get(v, ()))
            if size > best:
                if first is None:
                    first = v
                best, popular = size, v
                if self.buckets.keys() == {"first"}:
                    break
        return first, popular

    def _activate(self, side, tape):
        first, popular = self._owners(side, tape)
        for key, pair in self.buckets.items():
            pair[side].append(first if key == "first" else popular)

    def next_front(self, axes):
        for side, axis in enumerate(axes):
            if self.front < axis.n:
                self._activate(side, axis.tapes[self.front])
        super().next_front(axes)

    def start(self, side, seen):
        self.partners = {key: pair[1-side] for key, pair in self.buckets.items()}
        self.uncovered = {key: len(bucket.keys) for key, bucket in self.partners.items()}
        super().start(side, seen)

    def _expose(self, side, value):
        for key, bucket in self.partners.items():
            self.uncovered[key] -= bucket.size(value)
            self.stats["discount_tests"] += 1
            if self.uncovered[key] < 0:
                raise ArithmeticError("duplicate strip discount")
        super()._expose(side, value)


class _Partition(_Jump):
    def strip(self, side, k):
        self.before = self.stats["calls"]
        self.pending = None
        self.charge = 0
        if self.meet.observe is not None:
            self.history = []
        if not super().strip(side, k):
            return False
        visits = self.stats["calls"]-self.before
        if self.pending is None:
            self.charge = visits
        if visits > self.charge:
            raise ArithmeticError("unfunded visit after partition")
        self.stats.update(strip_calls=visits, strip_charge=self.charge, strip_count=1)
        if self.meet.observe is not None:
            self.meet.observe.append((self.history, visits, self.charge, self.pending is not None))
        return True

    def candidate(self, other, tape):
        if self.pending is None:
            j = super().candidate(other, tape)
            if j == other.n:
                return j
            spend = self.stats["calls"]-self.before
            charges = self.meet.uncovered
            strategy = min(charges, key=charges.get)
            missing = charges[strategy]
            self.stats["offers"] += 1
            if self.meet.observe is not None:
                self.history.append(tuple(charges.values()))
            if not self.meet.policy(spend, missing):
                return j
            self.stats[strategy+"_switches"] += 1
            self.bucket = self.meet.partners[strategy]
            self.pending = self.bucket.complement(tape.seen, missing)
            self.lower = j
            self.charge = spend+missing
            self.stats.update(switches=1, covered=missing == 0, sorted_ranks=missing,
                              paid_before=spend)
            self.stats["peak_sort"] = max(self.stats["peak_sort"], missing)

        incoming = self.mask(tape)
        while self.pending:
            rank = self.pending.pop()
            self.stats["filtered"] += 1
            if (rank < self.lower or other.closed[rank] is not None
                    or incoming & other.masks[rank] or self.bucket.covers(rank, tape.seen)
                    or self.meet.limit(rank) >= rank):
                continue
            return rank
        return other.n


def guard(spent, remaining):
    return remaining <= spent+1


def empty(spent, remaining):
    return remaining == 0


def scan(spent, remaining):
    return False


def always(spent, remaining):
    return True


def solve(graph, left, right, *, guard_fraction=(1, 4), width=2, suffix=False, inverse=False,
          cap=None, compressed=True, policy=guard, observe=None, choice="both"):
    """Choose at most one sparse complement after an actual strip candidate."""
    join = partial(_Aggregate, policy=policy, observe=observe, choice=choice,
                   compressed=compressed, jump=True)
    return _play(graph, left, right, guard_fraction, width, "packed", suffix, inverse, cap,
                 _Partition, join)
