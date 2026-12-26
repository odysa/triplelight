"""A target-specific negative certificate may skip a *part* of another BFS."""
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import chain

from .pool import gate
from .rotations import Schedule


@dataclass(frozen=True)
class Bounds:
    deterministic: F
    mixture: F
    certified: bool
    reverse_probability: F


def bounds(f, b):
    """Exact deterministic value and a two-action lottery with tightness test."""
    if type(b) is not int or not 0 <= b <= f.n or f.short < 4 * f.n - 1:
        raise ValueError("expected 0 <= b <= n and L >= 4n - 1")
    t = f.n - b
    if not t:
        return Bounds(F(1), F(1), True, F(0))

    def excess(r):
        forward = f.common + 6 * (t - r) if r < t else 0
        return max(F(gate(f, r), f.cells), F(forward, f.short))

    total = f.common * t + 3 * t * (t + 1)
    a, z = F(gate(f, t), f.cells), F(total, f.n * f.short)
    certified = t == 1 or gate(f, t) * f.gate >= 4 * total
    return Bounds(1 + min(map(excess, range(t + 1))), 1 + a * z / (a + z), certified, z / (a + z))


def mixture(f, b):
    """Reverse through the first t splices, or rotate b hints and t gates."""
    p = bounds(f, b).reverse_probability
    if p:
        yield p, Schedule(f.n - b, tuple(range(f.n - b, f.n)), ())
    for start in range(f.n):
        order = tuple((start + j) % f.n for j in range(f.n))
        yield (1 - p) / f.n, Schedule(0, order[:b], order[b:])


def _walk(adjacency, root, forbidden, receipts, skip):
    """Single-predicate DAG tapes. A skip never changes paid history."""
    queue = [root]
    for u in queue:
        if u in skip:
            continue
        previous = None
        for v in chain(adjacency.get(u, ()), (None,)):
            key = (u, previous)
            if key in receipts or v in forbidden:
                raise ArithmeticError("repeated posting or positive demand")
            receipts[key] = v
            if v is not None:
                queue.append(v)
            previous = v
            yield v


def _closed(hub, target, receipts):
    """Recover a complete negative proof using only paid posting cells."""
    queue, seen = [hub], {hub}
    for u in queue:
        if u == target:
            raise ArithmeticError("hub reaches the goal")
        last = None
        while True:
            if (u, last) not in receipts:
                raise ArithmeticError("missing posting in negative proof")
            value = receipts[u, last]
            if value is None:
                break
            if last is not None and value <= last:
                raise ArithmeticError("unsorted hub posting")
            last = value
            if last not in seen:
                queue.append(last)
                seen.add(last)
    return seen


def run(f, data, b, plan):
    """Count events in the public family. Every paid event is a fresh cell."""
    roles = (*range(plan.reverse), *plan.hints, *plan.order)
    if plan.reverse < 0 or len(plan.hints) != b or sorted(roles) != list(range(f.n)):
        raise ValueError("expected a partition of the alternatives")
    sources = [s for s, _ in data.rows]
    target = data.rows[0][1]
    out, incoming = data.graph.orient(False)
    degrees = {v: len(out.get(v, ())) for v in data.graph.nodes}
    forward, reverse, skip = {}, {}, set()
    backward = _walk(incoming, target, set(sources), reverse, ())

    def finish_reverse():
        for _ in backward:
            pass
        return len(forward) + len(reverse)

    # The only uncharged adjacency observations are these b inspections.
    for i in plan.hints:
        neighbor, = out[data.gates[i]]
        if degrees[neighbor]:
            return finish_reverse()
    for i in range(plan.reverse):
        while len(reverse) < gate(f, i + 1):
            value = next(backward)
        if value == data.tips[i]:
            return finish_reverse()

    tapes = [_walk(out, s, {target}, forward, skip) for s in sources]
    for i in plan.order:
        for _ in range(6 if skip else f.gate):
            value = next(tapes[i])
        if degrees[value]:
            return finish_reverse()
        if not skip:
            skip.update(_closed(forward[sources[i], None], target, forward))

    # If the policy inspected every untested gate, there might have
    # been no forward trial. Close the hub during the first exhaustion.
    for i, tape in enumerate(tapes):
        for _ in tape:
            pass
        if not skip:
            skip.update(_closed(forward[sources[i], None], target, forward))
    return len(forward) + len(reverse)
