"""Credit a fixed source edge, optionally retaining one shared continuation cursor."""
from collections import OrderedDict
from dataclasses import dataclass
from fractions import Fraction

from .graph import Cursor, complete
from .rectangle import _reached, require_source_edge, weights
from .rectangle_cut import minimum_rectangle


@dataclass
class CreditCount:
    count: int = 0
    paired_rounds: int = 0
    shared_steps: int = 0
    inspected: int = 0
    scanned: int = 0
    matched: int = 0
    prepaid: int = 0
    fixed_count: int = 0
    reverse_count: int = 0
    shared_count: int = 0

    @property
    def work(self):
        return 2 * self.paired_rounds + self.shared_steps


def credited_count(graph, left, right, anchor, *, rate=1, plus=True, inverse=False,
                   matching=False, frontload=False, lockstep=False):
    """Buy at most floor(rate * i) shared events before the ith paired round."""
    if type(rate) not in (int, Fraction) or rate < 0:
        raise ValueError("expected a nonnegative rational rate")
    if frontload and not 0 < rate <= 1:
        raise ValueError("prepayment requires a rate in (0, 1]")
    if lockstep and rate != 1:
        raise ValueError("simultaneous purchases require unit rate")
    numerator, denominator = rate.numerator, rate.denominator
    left, right = weights(left), weights(right)
    require_source_edge(graph, left, anchor, inverse)
    out = CreditCount()
    if not left or not right:
        return out

    forward, reverse = graph.orient(inverse)
    ranks = {s: i for i, s in enumerate(left)}
    remaining = sum(left.values())
    current = 0
    pending = OrderedDict((t, Cursor(t, reverse)) for t in right)
    paid = {}
    continuation = Cursor(anchor, forward) if rate else None

    def settle(t):
        # This target may belong to the current pivot, an earlier pivot in
        # this row, an untouched column, or an already-closed column.
        if t in pending:
            del pending[t]
            mass = remaining
        elif t in paid:
            del paid[t]
            mass = remaining - current
        else:
            return 0
        value = mass * right[t]
        out.count += value
        return value

    def advance_shared():
        hit = continuation.step()
        out.shared_steps += 1
        if hit is not None:
            out.shared_count += settle(hit)

    def advance(f, t):
        r = pending[t]
        answer = graph.free(f.root, t, plus)
        while answer is None:
            if t in f.arrived or f.root in r.arrived:
                return True
            if f.done or r.done:
                return False
            if continuation is not None and not lockstep:
                quota = (out.paired_rounds + 1) * numerator // denominator
                while out.shared_steps < quota and not continuation.done:
                    advance_shared()
                    if t not in pending:
                        return True
            f.step()
            r.step()
            out.paired_rounds += 1
            if lockstep and not continuation.done and out.shared_steps < out.paired_rounds:
                advance_shared()
            if anchor in r.arrived:
                out.reverse_count += settle(t)
            if t not in pending:
                return True
        return answer

    out.fixed_count = settle(anchor)
    if frontload:
        # Every nonfree disjoint pair needs one distinct event, even if a
        # single shared cursor supplies all such discoveries.
        bound = sum(graph.free(s, t, plus) is None for s, t in zip(left, pending))
        while pending and not continuation.done and out.shared_steps < bound * numerator // denominator:
            advance_shared()
        out.prepaid = out.shared_steps
    warm = {}
    if matching:
        for s, t in zip(left, right):
            if t in pending and graph.free(s, t, plus) is None:
                warm[s] = Cursor(s, forward)
                advance(warm[s], t)
                out.matched += 1

    for s, rank in ranks.items():
        if not pending:
            break
        current = left[s]
        f = warm.pop(s) if s in warm else Cursor(s, forward)
        while pending:
            t = next(iter(pending))
            out.inspected += 1
            answer = advance(f, t)
            if t in pending:
                r = pending.pop(t)
                if r.done:
                    for u in _reached(r, graph, plus):
                        out.scanned += 1
                        if ranks.get(u, -1) >= rank:
                            out.count += left[u] * right[t]
                else:
                    paid[t] = r
                    if answer:
                        out.count += current * right[t]
            if f.done:
                for v in _reached(f, graph, plus):
                    out.scanned += 1
                    if v in pending:
                        out.count += current * right[v]
                break
        pending.update(paid)
        paid.clear()
        remaining -= current
    return out


@dataclass
class CreditPlan:
    shared: int
    forward: dict
    reverse: dict

    @property
    def cost(self):
        return self.shared + sum(self.forward.values()) + sum(self.reverse.values())


def breakpoints(graph, left, right, anchor, *, plus=True, inverse=False, max_events=500_000):
    """Exact costs at zero and all useful continuation prefixes. Budget is per solve."""
    left, right = weights(left), weights(right)
    require_source_edge(graph, left, anchor, inverse)
    residual = dict(right)
    residual.pop(anchor, None)
    forward, _ = graph.orient(inverse)

    def solve(length):
        choice = minimum_rectangle(graph, left, residual, plus=plus, inverse=inverse,
                                   anchor=anchor, source_credit=True, max_events=max_events)
        return CreditPlan(length, choice.forward, {t: choice.reverse.get(t, 0) for t in right})

    yield solve(0)
    if not left or not residual:
        return
    walk = complete(anchor, forward, max_events)
    for t, level in walk.arrivals.items():
        if t in residual:
            del residual[t]
            yield solve(level)
            if not residual:
                break
