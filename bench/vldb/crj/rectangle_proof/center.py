"""Implicit paired schedule with a single positive witness and an ordered cold list."""
from collections import Counter
from dataclasses import dataclass

from .layer_price import Price, certify
from .reserve import MAX, _factor


POLICIES = ("row", "probe", "match", "center", "pilot", "capped", "guarded")
_DEFER = object()


class _Tape:
    def __init__(self, stream):
        self.stream = stream
        self.seen = set()
        self.events = []
        self.done = False

    def buy(self):
        v, self.done = next(self.stream)
        self.events.append(v)
        if v is not None:
            self.seen.add(v)
        return v


class _Run:
    def __init__(self, graph, left, right, inverse, cap):
        self.sides = [{x: _Tape(graph.stream(int(inverse) ^ side, x)) for x in keys}
                      for side, keys in enumerate((left, right))]
        self.calls = self.paid = self.deferred = 0
        self.cap = cap

    def decide(self, s, t, stop=None):
        self.calls += 1
        a, b = self.sides[0][s], self.sides[1][t]
        shared = not a.seen.isdisjoint(b.seen)
        while True:
            if t in a.seen or s in b.seen or shared:
                return True
            if a.done or b.done:
                return False
            if stop is not None and self.paid + 2 > stop:
                self.deferred += 1
                return _DEFER
            if self.cap is not None and self.paid + 2 > self.cap:
                return None
            x, y = a.buy(), b.buy()
            self.paid += 2
            shared = x in b.seen or y in a.seen

    def common(self):
        f, r = [Counter(v for tape in side.values() for v in tape.seen) for side in self.sides]
        return min((v for v in f if r[v]), key=lambda v: (-f[v] * r[v], v), default=None)

    def price(self):
        lower = certify(*[{x: tape.events for x, tape in side.items()} for side in self.sides])
        if lower.paid != self.paid:
            raise ArithmeticError("charged twice or omitted a prefix")
        return lower


@dataclass(frozen=True)
class Result:
    count: int | None
    calls: int
    matches: int
    bulk: int
    residual: int
    witness: int | None
    paid: int
    compulsory: int
    early: int
    deferred: int
    price: Price


def solve(graph, left, right, *, policy="pilot", inverse=False, cap=None, guard=(1, 4)):
    """Distinct weighted keys in the chosen order. Single known predicate, plus only."""
    if policy not in POLICIES:
        raise ValueError("unknown order")
    if not graph.known:
        raise ValueError("known predicate required")
    numerator, denominator = guard
    if not 0 <= numerator <= denominator or denominator <= 0:
        raise ValueError("guard ratio outside the unit interval")
    left, right = _factor(left.items()), _factor(right.items())
    job = _Run(graph, left, right, inverse, cap)
    first, second = job.sides
    verdicts = []
    hub = None
    walked = bulk = early = compulsory = 0

    def finish(count):
        if count is not None:
            if job.calls - job.deferred + bulk != len(left) * len(right):
                raise ArithmeticError("partial coverage")
            if count > MAX:
                raise OverflowError("COUNT outside the projected contract")
        return Result(count, job.calls, len(verdicts), bulk, walked, hub, job.paid,
                      compulsory, early, job.deferred, job.price())

    if policy != "row":
        for s, t in zip(left, right):
            if cap is not None and job.paid + 2 > cap:
                return finish(None)
            first[s].buy()
            second[t].buy()
            job.paid += 2
        compulsory = job.paid
    if policy not in ("row", "probe"):
        seed = 0
        for s, t in zip(left, right):
            stop = None
            if verdicts and policy in ("capped", "guarded"):
                stop = job.paid + seed
                if policy == "guarded":
                    stop = min(stop, compulsory + compulsory * numerator // denominator)
            yes = job.decide(s, t, stop)
            if not verdicts:
                seed = job.paid - compulsory
                compulsory = job.paid
            early = job.paid - compulsory
            if yes is _DEFER:
                break
            if yes is None:
                return finish(None)
            verdicts.append(yes)
            if policy in ("pilot", "capped", "guarded"):
                x, y = first[s].events[-1], second[t].events[-1]
                if hub is None:
                    if x is None or x != y:
                        break
                    hub = x
                elif hub not in first[s].seen or hub not in second[t].seen:
                    break
        if policy == "center":
            hub = job.common()

    # The header is at n. A column is removed exactly once when its
    # reverse cursor has arrived at the selected witness.
    keys = list(right)
    n = len(keys)
    successor = [n] * (n + 1)
    for j in reversed(range(n)):
        if hub not in second[keys[j]].seen:
            successor[j], successor[n] = successor[n], j
    total, mass = 0, sum(right.values())
    for i, s in enumerate(left):
        previous, j = n, 0
        value = mass
        while j < n:
            if hub in first[s].seen:
                stop = successor[previous]
                bulk += stop - j - int(j <= i < min(stop, len(verdicts)))
                j = stop
                if j == n:
                    break
            t = keys[j]
            walked += 1
            yes = verdicts[i] if i == j < len(verdicts) else job.decide(s, t)
            if yes is None:
                return finish(None)
            if not yes:
                value -= right[t]
            if successor[previous] == j:
                if hub in second[t].seen:
                    successor[previous] = successor[j]
                else:
                    previous = j
            j += 1
        total += left[s] * value
    return finish(total)
