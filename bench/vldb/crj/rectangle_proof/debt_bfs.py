"""Online paired insertions against a row-major BFS reference.

A shadow can consume only events already paid by the real cursors.
The reference implementation spends quadratic *decision* work deliberately.
"""
from collections import Counter

from .debt_prices import Diagonals
from .reserve import MAX, _factor


PLANS = ("probe", "fixed", "rolling", "checkpoint", "partial", "combined", "prices",
         "untagged", "tagged")
_REPLAY = {"checkpoint", "partial", "combined", "prices", "untagged", "tagged"}


class _Tape:
    def __init__(self, key, stream):
        self.key = key
        self.stream = stream
        self.depth = 0
        self.seen = {}
        self.done = False
        self.events = []
        self.labels = None

    def shadow(self):
        tape = _Tape(self.key, None)
        tape.depth, tape.done = self.depth, self.done
        tape.seen, tape.events = self.seen.copy(), self.events
        return tape

    def advance(self):
        if self.done:
            raise ArithmeticError("advance after exhaustion")
        if self.stream is not None:
            self.events.append(next(self.stream))
        event = self.events[self.depth]
        self.depth += 1
        value, self.done = event
        if value is not None:
            self.seen[value] = None
        return event


class _View:
    def __init__(self, axes):
        self.axes = axes
        self.paid = 0
        self.work = Counter()
        self.meter = None
        self.tags = None
        self.covered = 0

    def shadow(self):
        copy = _View([[t.shadow() for t in side] for side in self.axes])
        copy.paid = self.paid
        copy.work["opening_copies"] = sum(len(t.seen) for side in self.axes for t in side)
        return copy

    def round(self, i, j):
        events = []
        if self.tags is not None and self.axes[0][i].stream is not None:
            self.tags.append(0)
        for side, index in enumerate((i, j)):
            tape = self.axes[side][index]
            ev = tape.advance()
            if self.tags is not None:
                start, ids = tape.labels
                if tape.stream is not None:
                    ids.append(len(self.tags)-1)
                else:
                    tag = ids[tape.depth-start-1]
                    if self.tags[tag]:
                        self.covered += 2
                    self.tags[tag] ^= 1
                    self.work["tag_tests"] += 1
            if self.meter is not None:
                self.meter.update(self, index, side, ev)
            events.append(ev)
        self.paid += 2
        self.work["events"] += 2
        return events[0][0], events[1][0]

    def _present(self, value, tape):
        if value is None:
            return False
        self.work["memberships"] += 1
        return value in tape.seen

    def _first(self, a, b):
        if self._present(a.key, b) or self._present(b.key, a):
            return True
        small, large = (a, b) if len(a.seen) <= len(b.seen) else (b, a)
        return any(self._present(x, large) for x in small.seen)

    def decide(self, i, j, *, resume=False):
        """Return None only when the replay is waiting for an unpaid event."""
        a, b = self.axes[0][i], self.axes[1][j]
        if not resume:
            self.work["starts"] += 1
            self.work["proof_tests"] += 1
            if self._first(a, b):
                return True
            if a.done or b.done:
                return False
        while True:
            if a.stream is None:
                self.work["availability"] += 1
                if a.depth == len(a.events) or b.depth == len(b.events):
                    return None
            x, y = self.round(i, j)
            self.work["proof_tests"] += 1
            if x == b.key or y == a.key or self._present(x, b) or self._present(y, a):
                return True
            if a.done or b.done:
                return False


class _History:
    """Replay an ordinary prefix, leaving the first blocked cell resumable."""
    def __init__(self, paid):
        self.shadow = paid.shadow()
        self.position = 1
        self.waiting = False
        self.failed_at = -1

    def follow(self, paid, limit):
        view = self.shadow
        if self.waiting and self.failed_at == paid.paid:
            view.work["unchanged"] += 1
            return
        while self.position < limit:
            i, j = divmod(self.position, len(view.axes[1]))
            if self.waiting:
                view.work["resume_tests"] += 1
            verdict = view.decide(i, j, resume=self.waiting)
            if verdict is None:
                self.waiting = True
                self.failed_at = paid.paid
                view.work["blocked"] += 1
                return
            if self.waiting:
                view.work["resumed"] += 1
            self.waiting = False
            self.position += 1


class _Control:
    def __init__(self, view, plan, audit):
        self.plan, self.view = plan, view
        self.audit = audit
        self.meter = self.history = None
        self.room = view.paid // 4
        self.debt = 0
        self.log = Counter(opening=view.paid)
        if plan in _REPLAY:
            self.history = _History(view)
        if plan != "probe":
            copy = self.history.shadow if self.history else None
            self.meter = view.meter = Diagonals(view, copy, plan == "prices")
            if copy:
                copy.meter = self.meter
            if plan == "tagged":
                copy.tags = view.tags = bytearray()
                copy.covered = view.paid
                for physical, shadow in zip(view.axes, copy.axes, strict=True):
                    for a, b in zip(physical, shadow, strict=True):
                        a.labels = b.labels = (a.depth, [])

    def update(self, position):
        """Refresh before a proposed extra round, or after the final obligation."""
        q, u, pending = self.view, None, False
        if self.history:
            self.history.follow(q, position)
            u, pending = self.history.shadow, self.history.waiting
            if not pending or self.plan != "checkpoint":
                prior = self.debt
                self.debt = min(prior, q.paid - u.paid)
                self.log["partial_refund" if pending else "complete_refund"] += prior - self.debt
        lower = 0
        if self.plan == "checkpoint" and not pending:
            lower = min(u.paid + self.meter.shadow, q.paid + self.meter.count)
        elif self.plan == "partial":
            lower = u.paid + self.meter.shadow
        elif self.plan in ("rolling", "combined", "prices", "untagged", "tagged"):
            lower = q.paid + self.meter.count - self.debt + int(pending)
            if u:
                lower = max(lower, u.paid + self.meter.shadow)
                if self.plan == "prices":
                    self.log["price_gain"] += int(u.paid + self.meter.quote > lower)
                    lower = max(lower, u.paid + self.meter.quote)
            lower += lower % 2
        self.room = max(self.room, lower // 5)
        if self.plan in ("untagged", "tagged"):
            coverage = u.covered if self.plan == "tagged" else 2*u.paid - q.paid
            self.log["coverage"] = max(self.log["coverage"], coverage)
            self.room = max(self.room, coverage // 4)
        self.log["quotes"] += 1
        if self.audit:
            self.audit(self, position, lower)

    def insert(self, k):
        self.view.round(k, k)
        self.debt += 2
        self.log["inserted"] += 2
        if self.debt > self.room:
            raise ArithmeticError("unfunded probe")

    def report(self, count):
        out = dict(count=count, paid=self.view.paid, work=dict(self.view.work),
                   allowance=self.room, debt=self.debt, control=dict(self.log))
        if self.history:
            out["replay"] = dict(self.history.shadow.work)
        if self.view.tags is not None:
            out["round_tags"] = dict(ids=2 * len(self.view.tags), bits=len(self.view.tags))
        if self.meter:
            meter = self.meter
            out["prices"] = dict(proof_tests=meter.probes, memberships=meter.lookups,
                                 updates=meter.updates, cut_prices=meter.quoted)
        return out


def solve(graph, left, right, *, plan, inverse=False, backward=False, audit=None):
    """Single known plus predicate. The optional audit receives decisions read-only."""
    if not graph.known or plan not in PLANS:
        raise ValueError("invalid predicate or scheduling mode")
    left, right = _factor(left.items()), _factor(right.items())
    axes = [[_Tape(key, graph.stream(side ^ int(inverse), key)) for key in keys]
            for side, keys in enumerate((left, right))]
    view = _View(axes)
    n, m = len(left), len(right)
    width = min(n, m)
    for i in range(width):
        view.round(i, i)
    if width == 0:
        return _Control(view, plan, audit).report(0)
    initial = view.decide(0, 0)
    a, b = list(left.values()), list(right.values())
    count = a[0] * b[0] if initial else 0
    control = _Control(view, plan, audit)
    step = -1 if backward else 1
    k = width - 1 if backward else 1
    paused = -1
    for position in range(1, n * m):
        while plan != "probe" and paused != view.paid and 0 < k < width:
            # A request at the next ordinary coordinate is mandatory work.
            if k * (m+1) <= position or not control.meter.pending[k]:
                k += step
                continue
            control.update(position)
            if control.debt + 2 > control.room:
                if plan == "fixed":
                    k = 0
                elif not control.history or control.history.waiting:
                    paused = view.paid
                break
            control.insert(k)
        i, j = divmod(position, m)
        if view.decide(i, j):
            count += a[i] * b[j]
    control.update(n*m)
    if count > MAX:
        raise OverflowError("COUNT outside the projected contract")
    return control.report(count)
