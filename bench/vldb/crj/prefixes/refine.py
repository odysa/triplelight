"""Sandwich the exact certificate cut between two completions of a prefix transcript."""

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction

from ..oracle.cut import FREE, Certificate, minimum
from ..oracle.graph import Cursor, LimitExceeded, meetings, pairs
from ..oracle.replay import check_trace, simulate


class Prefix:
    """Private event inspector. No online scheduling or answer code is reused here."""

    def __init__(self, root, adjacency):
        self.root = root
        self.cursor = Cursor(root, adjacency)
        self.arrivals = {}

    @property
    def length(self):
        return self.cursor.length

    def read(self, until):
        while self.length < until and not self.cursor.done:
            vertex = self.cursor.step()
            if vertex is not None:
                self.arrivals.setdefault(vertex, self.length)

    def bounds(self, destination, infinity):
        if destination in self.arrivals:
            rank = self.arrivals[destination]
            return rank, rank
        if self.cursor.done:
            return self.length, self.length
        return self.length + 1, infinity


@dataclass(frozen=True)
class Budget:
    extra_events: int = 500_000
    intersections: int = 4_000_000
    passes: int = 64
    pairs: int = 4096
    events: int = 65_536


class Inspection:
    def __init__(self, graph, trace, budget, solver):
        self.solver = solver
        self.trace = trace
        self.budget = budget
        self.work = len(trace["events"])
        self.free = {(s, t) for s, t, _ in trace["zero"]}
        self.profiles = {}
        self.spent = self.probes = 0
        self.demand = pairs(trace["pairs"])
        adjacency = dict(zip("fr", graph.orient(trace["inverse"])))
        paid = Counter((event[3], event[4]) for event in trace["events"])
        for s, t in self.demand:
            if (s, t) not in self.free:
                for key in (("f", s), ("r", t)):
                    if key not in self.profiles:
                        side, root = key
                        cursor = self.profiles[key] = Prefix(root, adjacency[side])
                        cursor.read(paid[key])
        if sum(c.length for c in self.profiles.values()) != self.work:
            raise ValueError("profile lengths disagree with paid events")

    def cuts(self):
        optimistic, observed = {}, {}
        for s, t in self.demand:
            pair = s, t
            if pair in self.free:
                optimistic[pair] = observed[pair] = FREE
                continue
            f, r = self.profiles["f", s], self.profiles["r", t]
            a, upper_a = f.bounds(t, self.work + 1)
            b, upper_b = r.bounds(s, self.work + 1)
            shared = []
            if self.trace["strategy"] == "meeting":
                probes = min(len(f.arrivals), len(r.arrivals))
                if self.probes + probes > self.budget.intersections:
                    raise LimitExceeded("meeting_probes")
                self.probes += probes
                if len(f.arrivals) <= len(r.arrivals):
                    shared = list(meetings(f, r))
                else:
                    shared = [(x, y) for y, x in meetings(r, f)]
            optimistic[pair] = Certificate.witnesses(a, b, shared)
            observed[pair] = Certificate.witnesses(upper_a, upper_b, shared)
        return minimum(optimistic, solver=self.solver), minimum(observed, solver=self.solver)

    def refine(self, plan, ceiling):
        # Every missing threshold on the optimistic cut buys exactly one
        # unknown event. Read a geometric chunk, never beyond the incumbent.
        before = self.spent
        for side, lengths in (("f", plan.forward), ("r", plan.reverse)):
            for root, need in lengths.items():
                p = self.profiles.get((side, root))
                if p is None or p.length >= need:
                    continue
                remaining = self.budget.extra_events - self.spent
                if not remaining:
                    return self.spent > before
                old = p.length
                p.read(min(ceiling, old + remaining, max(1, 2 * old)))
                if p.length <= old:
                    raise ArithmeticError("unresolved cut cannot buy an exhausted coordinate")
                self.spent += p.length - old
        if self.spent == before:
            raise ArithmeticError("strict cut gap without an unknown coordinate")
        return True

    def solve(self):
        lower, upper = (self.work + 1) // 2, self.work
        initial = None
        history = []
        passes = 0
        reason = "passes"
        for _ in range(self.budget.passes):
            try:
                best, incumbent = self.cuts()
            except LimitExceeded as error:
                reason = str(error)
                break
            passes += 1
            if not lower <= best.cost <= incumbent.cost <= upper:
                raise ArithmeticError("invalid or nonmonotone certificate bounds")
            lower, upper = best.cost, incumbent.cost
            history.append(
                dict(lower=lower, upper=upper, extra_events=self.spent, intersection_checks=self.probes)
            )
            if initial is None:
                initial = [lower, upper]
            if lower == upper:
                reason = "exact"
                break
            if passes < self.budget.passes and not self.refine(best, upper):
                reason = "extra_events"
                break
            if self.spent - history[-1]["extra_events"] > lower:
                raise ArithmeticError("refinement costs more than its cut")
        exact = lower == upper
        return dict(
            work=self.work,
            initial=initial,
            lower=lower,
            upper=upper,
            exact=exact,
            ratio=str(Fraction(self.work, lower)) if exact and lower else None,
            passes=passes,
            extra_events=self.spent,
            intersection_checks=self.probes,
            stopped="exact" if exact else reason,
            history=history,
        )


def assess(graph, trace, budget=Budget(), *, solver=None):
    """Reject a mismatched online trace before making any offline inference."""
    if any(type(n) is not int or n < 0 for n in vars(budget).values()) or not budget.passes:
        raise ValueError("invalid inspection budget")
    policy = trace["strategy"]
    if policy not in ("paired", "meeting"):
        raise ValueError("requires unconditional paired steps")
    if type(trace["inverse"]) is not bool or type(trace["plus"]) is not bool:
        raise ValueError("expected Boolean path flags")
    rows = pairs(trace["pairs"])
    if len(rows) > budget.pairs:
        raise LimitExceeded("distinct_pairs")
    replay = simulate(graph, rows, trace["plus"], trace["inverse"], policy, max_events=budget.events)
    check_trace(replay, trace)
    return dict(
        strategy=policy,
        pairs=len(rows),
        positive=sum(row[-1] for row in replay["decisions"]),
        **Inspection(graph, replay, budget, solver).solve(),
    )
