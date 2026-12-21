"""Fund early matches from a growing, ordinary top-left prefix.

Only illustrative event prices. The engine neither calls nor enables this model.
"""
from dataclasses import dataclass

from .center import _DEFER, _Run, Price
from .reserve import MAX, _factor


class _List:
    """Append in rank order and remove any active rank in constant time."""
    def __init__(self, n):
        self.head = n
        self.prev = [-1] * n + [n]
        self.next = [-1] * n + [n]

    def push(self, j):
        last = self.prev[self.head]
        self.prev[j], self.next[j] = last, self.head
        self.prev[self.head] = self.next[last] = j

    def discard(self, j):
        a, b = self.prev[j], self.next[j]
        if a != -1:
            self.next[a], self.prev[b] = b, a
            self.prev[j] = self.next[j] = -1


class _Axis:
    def __init__(self, entries, tapes):
        self.keys = list(entries)
        self.n = len(entries)
        self.value = entries
        self.index = {x: i for i, x in enumerate(entries)}
        self.tapes = tapes
        self.closed = [None] * self.n
        self.active, self.cold = _List(self.n), _List(self.n)
        self.weight = self.width = 0

    def insert(self, j, hub):
        x = self.keys[j]
        tape = self.tapes[x]
        if tape.done:
            self.closed[j] = j
            return
        self.weight += self.value[x]
        self.width += 1
        self.active.push(j)
        if hub not in tape.seen:
            self.cold.push(j)

    def update(self, j, step, hub):
        x = self.keys[j]
        tape = self.tapes[x]
        if hub in tape.seen or tape.done:
            self.cold.discard(j)
        if tape.done:
            self.weight -= self.value[x]
            self.width -= 1
            self.active.discard(j)
            self.closed[j] = step

    def at_entry(self, seen, step):
        # This role just exhausted. Recompute the entire strip, including
        # any opposite roles that closed *during* the same strip.
        value = 0
        for x in seen:
            i = self.index.get(x)
            if i is not None and i < step and self.closed[i] in (None, step):
                value += self.value[x]
        return value

    def after(self, seen, step):
        return sum(self.value[x] for x in seen if self.index.get(x, -1) > step)


@dataclass(frozen=True)
class Schedule:
    count: int | None
    paid: int
    calls: int
    common: int
    early: int
    switch: int | None
    planned: int
    deferred: int
    omitted: int
    closed_pairs: int
    released: int
    witness: int | None
    price: Price


class _Sweep:
    def __init__(self, job, left, right):
        self.job = job
        self.axes = [_Axis(axis, side) for axis, side in zip((left, right), job.sides)]
        self.hub = None
        self.omitted = self.closed_pairs = self.released = self.total = 0

    def release(self, side, i, k):
        # Every future partner has rank > k. This remains true in the
        # rectangular tail. No future partner was retired before this step.
        axis, other = self.axes[side], self.axes[1-side]
        x = axis.keys[i]
        tape = axis.tapes[x]
        self.released += 1
        self.closed_pairs += max(0, other.n - k - 1)
        self.total += axis.value[x] * other.after(tape.seen, k)

    def strip(self, side, k):
        axis, other = self.axes[side], self.axes[1-side]
        x = axis.keys[k]
        tape = axis.tapes[x]
        pending, mass = other.width, other.weight
        live = other.active.next[other.n]
        cold = other.cold.next[other.n]
        while not tape.done:
            j = cold if self.hub in tape.seen else live
            if j == other.n:
                break
            if j == cold:
                cold = other.cold.next[j]
            live = other.active.next[j]
            y = other.keys[j]
            yes = self.job.decide(y, x) if side else self.job.decide(x, y)
            if yes is None:
                return False
            pending -= 1
            if not yes:
                mass -= other.value[y]
            if other.tapes[y].done:
                self.release(1-side, j, k)
            other.update(j, k, self.hub)
        if tape.done:
            mass = other.at_entry(tape.seen, k)
            self.closed_pairs += pending
        else:
            self.omitted += pending
        self.total += axis.value[x] * mass
        return True

    def append(self, k):
        for side, axis in enumerate(self.axes):
            if k < axis.n:
                axis.insert(k, self.hub)
                if axis.closed[k] is not None:
                    self.release(side, k, k)


def _forecast(sweep, pairs):
    # A settled diagonal that misses the chosen label stops a pilot.
    # Unresolved diagonals are charged the seed's entire allowance.
    remaining = [0] * (len(pairs) + 1)
    f, r = sweep.job.sides
    for i in reversed(range(1, len(pairs))):
        s, t = pairs[i]
        a, b = f[s], r[t]
        if sweep.hub in a.seen and sweep.hub in b.seen:
            remaining[i] = remaining[i + 1]
        elif not (a.done or b.done or t in a.seen or s in b.seen or not a.seen.isdisjoint(b.seen)):
            remaining[i] = 1 + remaining[i + 1]
    return remaining


def solve(graph, left, right, *, guard=(1, 4), inverse=False, cap=None):
    """Fixed predicate plus, positive ordered factors, paired unit events only."""
    p, q = guard
    if q <= 0 or not 0 <= p <= q or not graph.known:
        raise ValueError("need a known predicate and a guard from zero through one")
    left, right = _factor(left.items()), _factor(right.items())
    job = _Run(graph, left, right, inverse, cap)
    sweep = _Sweep(job, left, right)
    f, r = job.sides
    pairs = list(zip(left, right))
    start = None
    early = common = planned = 0

    def finish(total):
        if total is not None:
            cells = job.calls - job.deferred + sweep.omitted + sweep.closed_pairs
            if cells != len(left) * len(right):
                raise ArithmeticError("wrong coverage")
            if not 0 <= total <= MAX:
                raise OverflowError("COUNT outside the projected contract")
        return Schedule(total, job.paid, job.calls, common, early, start, planned, job.deferred,
                        sweep.omitted, sweep.closed_pairs, sweep.released, sweep.hub, job.price())

    if not pairs:
        return finish(0)
    for s, t in pairs:
        if cap is not None and job.paid + 2 > cap:
            return finish(None)
        f[s].buy()
        r[t].buy()
        job.paid += 2
    s, t = pairs[0]
    opening = job.paid
    yes = job.decide(s, t)
    if yes is None:
        return finish(None)
    if yes:
        sweep.total = left[s] * right[t]
    if f[s].events[-1] == r[t].events[-1]:
        sweep.hub = f[s].events[-1]
    seed = job.paid - opening
    forecast = _forecast(sweep, pairs)
    sweep.append(0)
    settled = {}
    for k in range(1, max(len(left), len(right))):
        if start is None:
            common = job.paid
            if k < len(pairs) and sweep.hub is not None:
                amount = seed * forecast[k]
                if amount and q * amount <= p * common:
                    start, planned = k, amount
                    for j in range(k, len(pairs)):
                        s, t = pairs[j]
                        yes = job.decide(s, t, job.paid + seed)
                        early = job.paid - common
                        if yes is None:
                            return finish(None)
                        if yes is _DEFER:
                            break
                        settled[j] = yes
                        if sweep.hub not in f[s].seen or sweep.hub not in r[t].seen:
                            break
                    if early > planned:
                        raise ArithmeticError("unfunded reservation")
        for side, axis in enumerate(sweep.axes):
            if k < axis.n and not sweep.strip(side, k):
                return finish(None)
        if k < len(pairs):
            s, t = pairs[k]
            yes = settled[k] if k in settled else job.decide(s, t)
            if yes is None:
                return finish(None)
            if yes:
                sweep.total += left[s] * right[t]
        sweep.append(k)
    if start is None:
        common = job.paid
    return finish(sweep.total)
