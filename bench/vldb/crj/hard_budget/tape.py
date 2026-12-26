"""Bound actual full-profile cap optima without requesting another graph cell."""
from collections import deque
from math import ceil

from ..oracle.graph import LimitExceeded, identifier, pairs
from ..postings.refine import witness
from ..prefixes.refine import Budget
from ..prefixes.report import check, natural
from .choose import planner


class _Tape:
    def __init__(self, role, root):
        self.role = role
        self.root = root
        self.queue = deque([root])
        self.previous = None
        self.arrivals = {}
        self.keys = []

    def head(self):
        check(self.queue, "reading an exhausted tape")
        return self.role, self.queue[0], self.previous

    def step(self, value):
        self.keys.append(self.head())
        if value is None:
            self.queue.popleft()
        else:
            identifier(value)
            check(self.previous is None or value > self.previous, "unordered posting")
            if value not in self.arrivals:
                self.arrivals[value] = len(self.keys)
                if value != self.root:
                    self.queue.append(value)
        self.previous = value

    def threshold(self, endpoint):
        return self.arrivals.get(endpoint, len(self.keys) + bool(self.queue))


def _read(trace):
    check(trace["v"] == 1 and trace["strategy"] in ("paired", "meeting"), "wrong replay policy")
    free = {(s, t) for s, t, _ in trace["zero"]}
    demands = [row for row in pairs(trace["pairs"]) if row not in free]
    tapes, seen = {}, {}
    for s, t in demands:
        for root in (("f", s), ("r", t)):
            if root not in tapes:
                tapes[root] = _Tape(*root)
    check(len(trace["events"]) % 2 == 0, "unpaired delivery")
    demand = set(demands)
    for i, (turn, s, t, role, root, rank, value, done) in enumerate(trace["events"]):
        check((s, t) in demand and turn == i // 2 + 1 and role == "fr"[i % 2]
              and root == (s, t)[i % 2], "unexpected event")
        if i % 2:
            check([s, t] == trace["events"][i - 1][1:3], "different pivot within round")
        tape = tapes[role, root]
        check(seen.setdefault(tape.head(), value) == value, "inconsistent posting cell")
        tape.step(value)
        check(rank == len(tape.keys) and done is (not tape.queue), "incorrect exhaustion or rank")
    return demands, tapes, seen


def _extend(tapes, seen, limit):
    """One extra delivery per available root per pass, never a new cell."""
    active = deque(tapes.values())
    count = 0
    while active and count < limit:
        tape = active.popleft()
        if tape.queue and tape.head() in seen:
            tape.step(seen[tape.head()])
            active.append(tape)
            count += 1
    stopped = any(t.queue and t.head() in seen for t in active)
    return count, stopped


def _choices(demands, tapes, meeting, limit):
    certs, upper, lower, blocked = {}, {}, {}, set()
    probes = 0
    for key, tape in tapes.items():
        if tape.queue:
            guard = tape.role, None, tape.root
            blocked.add(guard)
            upper[key] = [*tape.keys, guard]
            lower[key] = [*tape.keys, tape.head()]
        else:
            upper[key] = lower[key] = list(tape.keys)
    for s, t in demands:
        f, r = tapes["f", s], tapes["r", t]
        if meeting:
            probes += min(len(f.arrivals), len(r.arrivals))
            if probes > limit:
                raise LimitExceeded("meeting_probe_limit")
        cert = witness(f, r, s, t, meeting)
        check(cert.decided(len(f.keys), len(r.keys)), "delivered prefixes do not suffice")
        certs[s, t] = cert
    return (upper, certs, blocked), (lower, certs, frozenset())


def _row(cap, original, extended, optimism, event_min):
    low = optimism(cap)
    if low is None:
        return dict(cap=cap, status="infeasible")
    lower = max(ceil(low.lower), event_min)
    plans = {}
    for name, solve in (("delivered", original), ("cached", extended)):
        bound = solve(cap)
        if bound is not None:
            plans[name] = (bound.plan.events, bound.plan.cells)
    row = dict(cap=cap, lower_events=lower, lower_support=low.support, plans=plans)
    if not plans:
        return dict(row, status="unknown")
    events, cells = min(plans.values())
    check(lower <= events and cells <= cap, "empty feasible interval")
    return dict(row, upper_events=events, upper_cells=cells, status="exact" if lower == events else "bounded")


def inspect(trace, caps=None, *, event_min=0, budget=Budget()):
    """The caller verifies free decisions and the optional historical lower bound."""
    if len(trace["pairs"]) > budget.pairs or len(trace["events"]) > budget.events:
        raise LimitExceeded("trace_limit")
    check(natural(event_min), "invalid historical minimum")
    demands, tapes, seen = _read(trace)
    if caps is None:
        caps = sorted({(len(seen) * n + 3) // 4 for n in range(1, 5)})
    meeting = trace["strategy"] == "meeting"
    original = _choices(demands, tapes, meeting, budget.intersections)[0]
    extra, stopped = _extend(tapes, seen, budget.extra_events)
    cached, optimism = _choices(demands, tapes, meeting, budget.intersections)
    del tapes, demands
    models = [planner(*model) for model in (original, cached, optimism)]
    rows = [_row(k, *models, event_min) for k in caps]
    return dict(events=len(trace["events"]), cells=len(seen), additional_cached_deliveries=extra,
                stopped_at_extra_limit=stopped, historical_event_minimum=event_min, budgets=rows)
