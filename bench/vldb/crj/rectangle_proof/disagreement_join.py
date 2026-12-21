"""Jointly discount both canonical owner labels in an oriented graph of disagreements."""
from collections import Counter, OrderedDict, deque
from functools import partial

from .partition_join import _Aggregate, _Partition, guard
from .two_ends import _play


class Orientation:
    """Append immutable owner bundles, then price strips without touching incoming arcs."""
    def __init__(self, stats, limit=None):
        if limit is not None and (type(limit) is not int or limit < 0):
            raise ValueError("expected a nonnegative arc budget per label")
        self.limit = limit
        self.stats = stats
        self.out = {}
        self.by_head = OrderedDict()
        self.keys = []
        self.weight = Counter()

    def _heads(self, head):
        return self.by_head.setdefault(head, OrderedDict())

    def _reverse(self, first, popular):
        return len(self.out.get(first, ())) > len(self.out.get(popular, ()))

    def _attach(self, tail, head, ranks):
        links = self.out.setdefault(tail, OrderedDict())
        self._heads(head)[tail] = links[head] = ranks
        self.stats["degree"] = max(self.stats["degree"], len(links))

    def _bundle(self, first, popular):
        """One orientation per unordered pair, even when its preferred endpoint changes."""
        a = self.by_head.get(first, {})
        b = self.by_head.get(popular, {})
        if popular in a:
            return a[popular]
        if first in b:
            return b[first]
        f, p = len(self.out.get(first, ())), len(self.out.get(popular, ()))
        if self.limit is not None and min(f, p) >= self.limit:
            return None
        tail, head = (popular, first) if self._reverse(first, popular) else (first, popular)
        ranks = []
        self._attach(tail, head, ranks)
        self.stats["arcs"] += 1
        return ranks

    def append(self, first, popular):
        ranks = None
        if first != popular:
            self.stats["disagreements"] += 1
            ranks = self._bundle(first, popular)
            if ranks is None:
                self.stats["omissions"] += 1
                first = popular
        if ranks is None:
            self.stats["unowned"] += first is None
            ranks = self._heads(first).setdefault(None, [])
        else:
            self.weight[popular] += 1
        self.weight[first] += 1
        ranks.append(len(self.keys))
        self.keys.append((first, popular))

    def start(self):
        self.seen = set()
        self.credit = Counter()

    def finish(self):
        """A fixed orientation needs no work at the end of a strip."""

    def _charged(self, vertex, head):
        """Hooks for post-strip policies that need to remember charged arcs."""

    def size(self, vertex):
        """Return the *newly* hit mass before the caller processes another distinct arrival."""
        if vertex in self.seen:
            raise ArithmeticError("repeated arrival")
        self.seen.add(vertex)
        overlap = self.credit[vertex]
        links = self.out.get(vertex, {})
        self.stats["cross_scans"] += len(links)
        for head, ranks in links.items():
            self._charged(vertex, head)
            if head in self.seen:
                overlap += len(ranks)
            else:
                self.credit[head] += len(ranks)
        self.stats["duplicate_hits"] += overlap
        return self.weight[vertex]-overlap

    def _move(self, tail, head):
        group = self.by_head[head]
        ranks = group.pop(tail)
        if not group:
            del self.by_head[head]
        self._attach(head, tail, ranks)
        self.stats["flips"] += 1

    def covers(self, rank, seen):
        first, popular = self.keys[rank]
        return first in seen or popular in seen

    def complement(self, seen, amount):
        pending = []
        if amount:
            self.stats["buckets"] += len(self.by_head)
            for head, links in self.by_head.items():
                if head in seen:
                    continue
                self.stats["incoming"] += len(links)
                for tail, ranks in links.items():
                    if tail not in seen:
                        pending.extend(ranks)
            if len(pending) != amount:
                raise ArithmeticError("wrong joint complement")
            pending.sort(reverse=True)
        return pending


class Reversed(Orientation):
    """Move to the first or last exposed endpoint, scanning only initial or all tails."""
    def __init__(self, stats, *, defer):
        self.defer = defer
        super().__init__(stats)

    def _reverse(self, first, popular):
        # Freeze the same initial tail for the two online policies and dynamic oracle.
        return False

    def _attach(self, tail, head, ranks):
        links = self.out.setdefault(tail, deque())
        links.append(head)
        self._heads(head)[tail] = ranks
        self.stats["degree"] = max(self.stats["degree"], len(links))

    def start(self):
        super().start()
        self.delayed = Counter()

    def _turn(self, tail, head):
        return not self.defer or head not in self.seen

    def size(self, vertex):
        if vertex in self.seen:
            raise ArithmeticError("repeated arrival")
        self.seen.add(vertex)
        overlap = self.credit[vertex]
        links = self.out.get(vertex, ())
        scans = len(links)-self.delayed[vertex]
        self.stats["cross_scans"] += scans
        self.stats["deferred_scans"] += self.delayed[vertex]
        for _ in range(scans):
            head = links.popleft()
            amount = len(self.by_head[head][vertex])
            if head in self.seen:
                overlap += amount
            elif self.defer:
                self.credit[head] += amount
            if self._turn(vertex, head):
                if self.defer and head not in self.seen:
                    self.delayed[head] += 1
                self._move(vertex, head)
            else:
                links.append(head)
        self.stats["duplicate_hits"] += overlap
        return self.weight[vertex]-overlap


class Toggle(Reversed):
    """Flip on each charge, even if the current head was already exposed."""
    def __init__(self, stats):
        super().__init__(stats, defer=True)

    def _turn(self, tail, head):
        return True


class Mirror(Toggle):
    """Flip only from a tied binary optimum. Infer a late second hit by its strip stamp."""
    def __init__(self, stats):
        self.last = {}
        self.tie = {}
        self.epoch = 0
        super().__init__(stats)

    def start(self):
        super().start()
        self.epoch += 1
        self.before = {}
        self.owed = Counter()

    def size(self, vertex):
        self.before[vertex] = self.last.get(vertex, 0)
        amount = super().size(vertex)
        self.last[vertex] = self.epoch
        self.stats["arc_marks"] += 1
        self.stats["binary_opt"] += self.owed[vertex]
        self.stats["late_ties"] += self.owed[vertex]
        return amount

    def _turn(self, tail, head):
        edge = min(tail, head), max(tail, head)
        prior, conditional = self.tie.get(edge, (-1, False))
        latest = self.before.get(head, self.last.get(head, 0))
        ambiguous = prior >= latest and (not conditional or self.before[tail] == prior)
        pending = ambiguous and head not in self.seen
        if pending:
            self.owed[head] += 1
            self.stats["conditional_ties"] += 1
        else:
            self.stats["binary_opt"] += 1
        self.tie[edge] = self.epoch, pending
        return ambiguous


class Balanced(Orientation):
    """One fixed choice at every offline tie, with a charged post-strip update pass."""
    def __init__(self, stats, *, high):
        self.select = max if high else min
        self.last = {}
        self.tie = {}
        self.epoch = 0
        super().__init__(stats)

    def _reverse(self, first, popular):
        return False

    def start(self):
        super().start()
        self.pending = []
        self.epoch += 1

    def _charged(self, vertex, head):
        self.pending.append((vertex, head))

    def finish(self):
        self.stats["post_scans"] += len(self.pending)
        self.stats["peak_post"] = max(self.stats["peak_post"], len(self.pending))
        for tail, head in self.pending:
            edge = min(tail, head), max(tail, head)
            # A hidden head-only strip since the last tie forces the online head.
            if head in self.seen or self.tie.get(edge, -1) < self.last.get(head, 0):
                self.tie[edge] = self.epoch
                self.stats["binary_opt"] += 1
                target = self.select(tail, head)
            else:
                del self.tie[edge]
                target = tail
            if target == tail:
                del self.out[tail][head]
                self._move(tail, head)
        for vertex in self.seen:
            self.last[vertex] = self.epoch
            self.stats["post_marks"] += 1
        self.pending = []


def factory(mode, degree=None):
    if mode == "fixed":
        return partial(Orientation, limit=degree)
    if degree is None:
        if mode in ("toggle", "mirror"):
            return Toggle if mode == "toggle" else Mirror
        if mode in ("move", "defer"):
            return partial(Reversed, defer=mode == "defer")
        if mode in ("low", "high"):
            return partial(Balanced, high=mode == "high")
    raise ValueError("only a fixed orientation accepts a degree cap")


class _Union(_Aggregate):
    def _partitions(self, choice, stats):
        return {"joint": tuple(choice(stats) for _ in range(2))}

    def _activate(self, side, tape):
        self.buckets["joint"][side].append(*self._owners(side, tape))

    def start(self, side, seen):
        self.buckets["joint"][1-side].start()
        super().start(side, seen)

    def end_strip(self):
        if getattr(self, "side", None) is not None:
            self.buckets["joint"][1-self.side].finish()
        super().end_strip()


def solve(graph, left, right, *, guard_fraction=(1, 4), width=2, suffix=False, inverse=False,
          cap=None, compressed=True, policy=guard, observe=None, degree=None, mode="defer"):
    """Price the exact union, or retain support alone on new pairs above a degree cap."""
    join = partial(_Union, policy=policy, observe=observe, choice=factory(mode, degree),
                   compressed=compressed, jump=True)
    return _play(graph, left, right, guard_fraction, width, "packed", suffix, inverse, cap,
                 _Partition, join)
