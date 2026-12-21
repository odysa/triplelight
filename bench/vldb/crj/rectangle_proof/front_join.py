"""Expiring rank pairs and a cumulative score excluding completed squares."""
from collections import Counter
from functools import partial

from .hot_join import Registry, _Changing
from .two_ends import _play


class _Open:
    """Surviving incidence ordinals, independent of arrival rank order."""
    def __init__(self):
        self.prev, self.next = [], []
        self.head = self.tail = -1
        self.size = 0

    def add(self, rank, front, expiries):
        i = len(self.next)
        self.prev.append(self.tail)
        self.next.append(-1)
        if rank < front:
            return
        if self.tail < 0:
            self.head = i
        else:
            self.next[self.tail] = i
        self.tail = i
        self.size += 1
        expiries.setdefault(rank, []).append((self, i))

    def remove(self, i):
        p, q = self.prev[i], self.next[i]
        if p < 0:
            self.head = q
        else:
            self.next[p] = q
        if q < 0:
            self.tail = p
        else:
            self.prev[q] = p
        self.size -= 1

    def below(self, limit):
        i = self.head
        while 0 <= i < limit:
            yield i
            i = self.next[i]


class Future(Registry):
    """Retire a proof exactly when both its ranks leave the future."""
    def __init__(self, width, stats, *, budget=None, price=True):
        super().__init__(width, stats, budget=budget)
        self.price = price
        self.front = 0
        self.future = {}, {}
        self.retire_lists, self.retire_pairs = {}, {}
        self.prices, self.spent = Counter(), Counter()

    def _value(self, vertex):
        return self.prices[vertex] if self.price else super()._value(vertex)

    def add(self, side, index, value):
        if self.overflow:
            return
        own = self.future[side]
        if value not in own:
            own[value] = _Open()
        own[value].add(index, self.front, self.retire_lists)
        opposite = self.future[1-side].get(value)
        if opposite is not None and len(own[value].next) >= 2:
            if index >= self.front:
                increment = len(opposite.next) - 1
            else:
                increment = opposite.size - int(opposite.head == 0)
            self.prices[value] += increment
        super().add(side, index, value)

    def _insert(self, first, second, interior):
        pair = first, second
        if max(pair) < self.front:
            raise ArithmeticError("attempted to revive an expired pair")
        if pair not in self.known:
            if self.budget is not None and len(self.known) == self.budget:
                self.overflow = True
                self.stats["overflow"] = 1
                self.stats["denied_at"] = self.stats["incidences"]
                self.stats["denied_front"] = self.front
                return False
            self.known.add(pair)
            self.retire_pairs.setdefault(max(pair), []).append(pair)
            self.stats["new_pairs"] += 1
            self.stats["peak_pairs"] = max(self.stats["peak_pairs"], len(self.known))
        self.stats["emitted"] += 1
        self.stats["interior" if interior else "emissions"] += 1
        return True

    def _store(self, value):
        left, right = (g[value] for g in self.groups)
        live_f, live_r = (g[value] for g in self.future)
        f, r = len(left), len(right)
        a, b = self.stored.get(value, (0, 0))
        self.stats["extensions"] += f-a + r-b
        for j in range(b, r):
            choices = range(a) if right[j] >= self.front else live_f.below(a)
            for i in choices:
                if not self._insert(left[i], right[j], i > 0 and j > 0):
                    return False
        for i in range(a, f):
            choices = range(r) if left[i] >= self.front else live_r.below(r)
            for j in choices:
                if not self._insert(left[i], right[j], i > 0 and j > 0):
                    return False
        self.stored[value] = f, r
        self.spent[value] = self._value(value)
        return True

    def expire(self, k):
        if self.front != k:
            raise ArithmeticError("front moved out of order")
        for chain, i in self.retire_lists.pop(k, ()):
            chain.remove(i)
            self.stats["expired_incidences"] += 1
        for pair in self.retire_pairs.pop(k, ()):
            self.known.remove(pair)
            self.stats["expired_pairs"] += 1
        self.front += 1

    def ready(self, i, j):
        if max(i, j) < self.front:
            raise ArithmeticError("consulted a completed square")
        return super().ready(i, j)

    def report(self):
        super().report()
        if not self.overflow:
            self.stats["potential"] = sum(self.spent.values())
            self.stats["useful"] = sum(self.prices.values())


class _Frontier(_Changing):
    def corner(self, k):
        if not super().corner(k):
            return False
        self.meet.expire(k)
        return True


def solve(graph, left, right, *, guard=(1, 4), width=2, suffix=False, inverse=False, cap=None,
          budget=None, price=True):
    """Budget live distinct pairs. Keep active masks on fallback."""
    if budget is not None and (type(budget) is not int or budget < 0):
        raise ValueError("expected a nonnegative pair budget")
    join = partial(Future, budget=budget, price=price)
    return _play(graph, left, right, guard, width, "packed", suffix, inverse, cap, _Frontier, join)
