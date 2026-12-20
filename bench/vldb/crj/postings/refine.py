"""Exact lower cuts from finite inspected prefixes and one named unseen key per stream."""
from dataclasses import dataclass
from functools import lru_cache

from ..oracle.cut import Certificate
from ..oracle.graph import Cursor, LimitExceeded
from .cut import minimum, value
from .model import Prices


@dataclass(frozen=True)
class Limits:
    events: int = 2_000_000
    extra: int = 4_000_000
    probes: int = 500_000_000
    passes: int = 64

    def __post_init__(self):
        if any(type(n) is not int or n < 0 for n in vars(self).values()):
            raise ValueError("expected nonnegative integer inspection limits")


class Profile:
    def __init__(self, role, root, edges, prices, completed):
        self.role = role
        self.prices = prices
        self.completed = completed
        self.cursor = Cursor(root, edges)
        self.arrivals = {}
        # The resume key is known before reading its answer.
        self.keys = [prices.key(role, self.cursor, None)]

    def extend(self, stop):
        old = self.cursor.length
        while self.cursor.length < stop and not self.cursor.done:
            head = self.cursor.pending[0]
            v = self.cursor.step()
            if v is not None:
                self.arrivals.setdefault(v, self.cursor.length)
            else:
                self.completed.add(head)
            if not self.cursor.done:
                self.keys.append(self.prices.key(self.role, self.cursor, v))
        return self.cursor.length - old

    def threshold(self, endpoint):
        # If absent, either a real exhaustion rank or the very next event.
        return self.arrivals.get(endpoint, len(self.keys))


@lru_cache(maxsize=4096)
def _axes(x, y):
    return Certificate(((0, y), (x, 0)))


def witness(f, r, s, t, meeting):
    x, y = f.threshold(t), r.threshold(s)
    if meeting and x > 1 and y > 1:
        short, long = f.arrivals, r.arrivals
        if len(short) > len(long):
            short, long = long, short
        # Root arrivals are direct witnesses already dominated by an axis.
        shared = [(f.arrivals[v], r.arrivals[v]) for v in short if v in long
                  and v != s and v != t and f.arrivals[v] < x and r.arrivals[v] < y]
        if shared:
            return Certificate.witnesses(x, y, shared)
    return _axes(x, y)


def _closed_lists(missing, streams, lengths, completed, edges, prices):
    """All unresolved axes can finish for free inside a closed paid subgraph."""
    if any(p.cursor.root not in p.completed for p in missing):
        return 0
    paid = set()
    for k, length in lengths.items():
        paid.update(streams[k][:length])
    reached = {(p.role, p.cursor.root) for p in missing}
    pending = list(reached)
    while pending:
        side, root = pending.pop()
        if root not in completed[side]:
            return 0
        # Every value in this list has been inspected through its end on
        # some stream in this role. Do not extend a partial adjacency.
        row = edges[side].get(root, ())
        for i in range(len(row) + 1):
            resume = (row[i - 1] if i else None) if prices.width == 1 else i // prices.width
            if (side, root, resume) not in paid:
                return 0
            if i < len(row) and (side, row[i]) not in reached:
                reached.add((side, row[i]))
                pending.append((side, row[i]))
    return len(reached)


def inspect(graph, plus, inverse, meeting, memo, union, *, prices=Prices(), limits=Limits(), solver=None):
    """Refine until the optimistic optimum itself buys only inspected prefixes."""
    if memo.answers != union.answers or memo.lengths.keys() != union.lengths.keys():
        raise ArithmeticError("online schedules disagree on demands or answers")
    profiles = {}
    completed = {"f": set(), "r": set()}
    closure = negative_lower = 0
    edges = dict(zip("fr", graph.orient(inverse)))
    initial = 0
    for key, length in memo.lengths.items():
        role, root = key
        p = profiles[key] = Profile(role, root, edges[role], prices, completed[role])
        length = max(length, union.lengths[key])
        if p.extend(length) != length:
            raise ArithmeticError("online prefix exceeds exhaustion")
        initial += length
    streams = {k: p.keys for k, p in profiles.items()}
    for run in (memo, union):
        if value(streams, run.lengths, prices) != run.paid:
            raise ArithmeticError("online cost disagrees with inspected keys")
    pairs = [pair for pair in memo.answers if graph.free(*pair, plus) is None]
    lower, upper = union.dual, min(union.paid, memo.paid)
    extra = probes = 0
    history = []
    reason = "passes"
    for _ in range(limits.passes):
        if lower == upper:
            break
        cells = {}
        try:
            for pair in pairs:
                s, t = pair
                f, r = profiles["f", s], profiles["r", t]
                if meeting:
                    probes += min(len(f.arrivals), len(r.arrivals))
                    if probes > limits.probes:
                        raise LimitExceeded("meeting_probes")
                cells[pair] = witness(f, r, s, t, meeting)
        except LimitExceeded as err:
            reason = str(err)
            break
        choice = minimum(streams, cells, prices, solver=solver)
        if not lower <= choice.cost <= upper:
            raise ArithmeticError("invalid or nonmonotone union-cost interval")
        lower = choice.cost
        missing = [profiles[k] for k, n in choice.lengths.items() if n > profiles[k].cursor.length]
        history.append([lower, extra, len(missing)])
        if missing and lower < upper and not prices.beta:
            closure = _closed_lists(missing, streams, choice.lengths, completed, edges, prices)
        if not missing or closure:
            upper = lower
        if lower == upper:
            # Ask how much the negative demands alone already force.
            # This is a lower bound even if every true answer were free.
            negatives = {k: cert for k, cert in cells.items() if not memo.answers[k]}
            if negatives:
                negative_lower = minimum(streams, negatives, prices, solver=solver).cost
            if negative_lower > lower:
                raise ArithmeticError("negative subproblem exceeds the optimum")
        del cells
        if lower == upper or len(history) == limits.passes:
            break
        if extra >= limits.extra:
            reason = "extra_events"
            break
        before = extra
        for p in missing:
            length = p.cursor.length
            cap = upper // prices.beta if prices.beta else upper * prices.width
            stop = min(cap, max(1, 2 * length), length + limits.extra - extra)
            extra += p.extend(stop)
            if extra >= limits.extra:
                break
        if extra == before:
            raise ArithmeticError("unseen optimistic prefix made no progress")
    if not union.dual <= lower <= upper or union.paid > 2 * lower:
        raise ArithmeticError("invalid certified interval")
    return dict(initial=initial, lower=lower, upper=upper, exact=lower == upper,
                stopped="exact" if lower == upper else reason, history=history,
                extra_events=extra, probes=probes, closure_vertices=closure, negative_lower=negative_lower)
