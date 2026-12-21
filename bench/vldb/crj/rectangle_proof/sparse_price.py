"""Certify the paired frontier by disjoint charges before completing an exact cut."""
from collections import Counter
from dataclasses import dataclass, replace

from ..oracle.cut import Allocation
from .reserve import matching
from .sparse_cut import _finish, _forced, _labels, _service, _start


@dataclass(frozen=True)
class Price:
    count: int
    roles: int
    exceptions: int
    paired: int
    marks_matching: int
    direct: int
    exhaustion: int
    omissions: int
    greedy: int
    trimmed: int
    upper: int
    full_bound: int = 0
    full_probes: int = 0

    def __post_init__(self):
        if not self.lower <= self.upper <= self.trimmed <= self.greedy <= self.paired:
            raise ArithmeticError("invalid certificate interval")

    @property
    def lower(self):
        return max(self.marks_matching + self.direct + self.exhaustion, self.omissions, self.full_bound)


def _witnesses(side, opposite, plus):
    # Prefer ordinary positive witnesses and avoid potential exhaustion
    # endpoints. Choosing a different valid witness only changes tightness.
    order = [t for t in opposite.live if not opposite.miss[t]]
    order.extend(t for t in opposite.live if opposite.miss[t])
    for v in side.live:
        if v not in side.marked:
            continue
        first = None
        for t in order:
            if opposite.live[t] == v or not plus and v == t or t in side.miss[v]:
                continue
            if t not in side.hard[v]:
                first = t
                break
            if first is None:
                first = t
        if first is None:
            raise ArithmeticError("a marked role lost every witness")
        yield v, first


def _end_cost(side, opposite, plus, v):
    tape = side.tapes[v]
    if tape.done:
        return tape.length
    # Every positive opposite ID has to occur in the complete tape.
    # Every reached nonseed must cost a list end in addition to the seed's.
    positive = len(opposite.live) - len(side.miss[v]) - (not plus and v in opposite.live)
    outside = sum(w not in opposite.live or not plus and w == v for w in tape.arrival)
    self_hit = v in tape.arrival or plus and v in opposite.live and v not in side.miss[v]
    return max(tape.length + 1, 2 * (positive + outside) + int(not self_hit))


def _additional(left, right, certs, plus, model):
    marks = list(_witnesses(left, right, plus))
    marks.extend((s, t) for t, s in _witnesses(right, left, plus))
    witness = set(marks)
    credits = Counter(s for s, _ in marks), Counter(t for _, t in marks)
    # Mutual marks charge different tokens even if they share a pair. A
    # role that exhausts is present, so its own mark uses its first token.
    # Count the reciprocal witness separately as it could use a later hit.
    for s, t in matching(left.residual, right.residual, plus):
        credits[0][s] += 1
        credits[1][t] += 1
    direct = 0
    for (s, t), cell in certs.items():
        if (s, t) in witness or t in left.miss[s] or len(cell.points) != 2:
            continue
        if model == "direct" or t in left.tapes[s].arrival and s in right.tapes[t].arrival:
            direct += 1
            credits[0][s] += 1
            credits[1][t] += 1
    free = []
    for side, other, used in ((left, right, credits[0]), (right, left, credits[1])):
        free.append({v: max(0, _end_cost(side, other, plus, v) - used[v])
                     for v in side.live if side.miss[v]})
    amount = 0
    for s, t in certs:
        if t in left.miss[s]:
            price = min(free[0][s], free[1][t])
            amount += price
            free[0][s] -= price
            free[1][t] -= price
    return direct, amount + _empty_sales(left, right, plus, free, credits)


def _empty_sales(left, right, plus, free, credits):
    # A single unit of residual capacity at an empty root can be sold
    # to any non-free opposite root with capacity still available.
    amount = 0
    for i, (side, opposite) in enumerate(((left, right), (right, left))):
        if len(side.live) == len(side.tapes):
            continue
        candidates = iter(opposite.tapes)
        t = next(candidates, None)
        for s in side.tapes:
            if s in side.live or credits[i][s] or free[i].get(s, 1) == 0:
                continue
            while t is not None:
                if not plus and s == t:
                    break
                if t not in free[1 - i]:
                    size = _end_cost(opposite, side, plus, t)
                    free[1 - i][t] = max(0, size - credits[1 - i][t])
                if free[1 - i][t]:
                    free[1 - i][t] -= 1
                    free[i][s] = 0
                    amount += 1
                    break
                t = next(candidates, None)
    return amount


def _penalties(side, opposite, plus):
    first = Counter(opposite.live.values())
    for s in side.tapes:
        if s not in side.live:
            yield 0
            continue
        late = len(opposite.live) - first[s] - len(side.miss[s])
        late -= not plus and s in opposite.live and opposite.live[s] != s
        # One late discovery can already pay the mark. A final end marker
        # at a negative partner is fresh if assigned to just one omission.
        owned = sum(len(opposite.miss[t]) == 1 for t in side.miss[s])
        yield max(0, late - 1) + owned


def _omissions(left, right, plus, lower, paired):
    n = len(left.tapes) + len(right.tapes)
    counts = [0] * (n + 1)
    for a, b in ((left, right), (right, left)):
        for price in _penalties(a, b, plus):
            counts[price] += 1
    # At y omissions at least n-y first tokens and one token from
    # every later failed pair are mandatory, independently of marks.
    first = (paired + n) // 2
    best = first
    for price, quantity in enumerate(counts):
        for _ in range(quantity):
            first -= 1
            lower += price
            best = min(best, max(first, lower))
    return best


def _candidate(left, right, certs, plus):
    a = {v: int(v in left.tapes) for v in left.keys}
    b = {v: int(v in right.tapes) for v in right.keys}
    for (s, t), cell in certs.items():
        _, x, y = min((max(0, x - a[s]) + max(0, y - b[t]), x, y)
                      for x, y in cell.points
                      if x <= left.tapes[s].length and y <= right.tapes[t].length)
        a[s], b[t] = max(a[s], x), max(b[t], y)
    greedy = sum(a.values()) + sum(b.values())
    skip_a = left.tapes.keys() - _forced(right, left, plus, b)
    skip_b = right.tapes.keys() - _forced(left, right, plus, a)
    saved = sum(a[s] for s in skip_a)
    drops = skip_a, ()
    gain = sum(b[t] for t in skip_b)
    if gain > saved:
        saved, drops = gain, ((), skip_b)
    if not plus:
        for s in left.tapes:
            if s not in skip_a or s not in skip_b:
                continue
            if a[s] + b[s] > saved:
                saved, drops = a[s] + b[s], ((s,), (s,))
    for values, keys in zip((a, b), drops):
        for v in keys:
            values[v] = 0
    plan = Allocation(a, b)
    plan.check(certs)
    return greedy, plan


def _neighbors(side, other, plus, weights):
    total = sum(weights.values())
    empty = sum(weights[t] for t in other.tapes if t not in other.live)
    least = total
    for v in side.tapes:
        if v in side.live:
            cost = empty + sum(weights[t] for t in side.miss[v])
            if not plus and v not in other.live:
                cost -= weights.get(v, 0)
        else:
            cost = total - (0 if plus else weights.get(v, 0))
        least = min(least, cost)
    return least


def _full(left, right, plus, target):
    # Either some whole shore exhausts, or a non-full vertex on each
    # shore forces its entire negative neighborhood to exhaust.
    a = {s: _end_cost(left, right, plus, s) for s in left.tapes}
    b = {t: _end_cost(right, left, plus, t) for t in right.tapes}
    mixed = _neighbors(left, right, plus, b) + _neighbors(right, left, plus, a)
    bound = min(sum(a.values()), sum(b.values()), mixed)
    extra = 0
    if bound < target:
        return bound, extra, None
    for side, costs in ((left, a), (right, b)):
        if sum(costs.values()) != bound or any(k > side.caps[v] for v, k in costs.items()):
            continue
        for v, size in costs.items():
            tape = side.tapes[v]
            while tape.length < size:
                tape.take()
                extra += 1
            if not tape.done:
                break
        else:
            x = {v: costs.get(v, 0) if side is left else 0 for v in left.keys}
            y = {v: costs.get(v, 0) if side is right else 0 for v in right.keys}
            return bound, extra, Allocation(x, y)
    return bound, extra, None


def solve(graph, sources, targets, *, plus=True, inverse=False, model="meeting"):
    """Return exact allocation, price certificate and optional fallback report."""
    left, right, pairs = _start(graph, sources, targets, plus, inverse, model)
    lower, paired = _service(left, right, pairs, plus, model)
    certs, count, _ = _labels(graph, left, right, pairs, plus, model, True)
    roles = len(left.tapes) + len(right.tapes)
    if lower == paired:
        vector = Allocation(*({v: int(v in axis.tapes) for v in axis.keys} for axis in (left, right)))
        price = Price(count, roles, len(pairs), paired, lower, 0, 0, lower, paired, paired, paired)
        return vector, price, None
    greedy, vector = _candidate(left, right, certs, plus)
    direct, exhausted = _additional(left, right, certs, plus, model)
    omissions = _omissions(left, right, plus, lower, paired)
    price = Price(count, roles, len(pairs), paired, lower, direct, exhausted, omissions,
                  greedy, vector.cost, vector.cost)
    if price.lower == price.upper:
        return vector, price, None
    left.bound(right, paired, lower, plus, True)
    right.bound(left, paired, lower, plus, True)
    bound, extra, full = _full(left, right, plus, price.lower)
    if full is not None:
        vector = full
    price = replace(price, upper=vector.cost, full_bound=bound, full_probes=extra)
    if price.lower == price.upper:
        return vector, price, None
    report, plan = _finish(graph, left, right, pairs, plus, model, True, (lower, paired))
    if report.count != count or not price.lower <= plan.cost <= price.upper:
        raise ArithmeticError("price excluded an exact optimum")
    return plan, price, report
