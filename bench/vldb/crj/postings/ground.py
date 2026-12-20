"""Arbitrary-order prefix cut with explicit exclusion of circular witnesses."""
from collections import defaultdict, deque
from heapq import heappop, heappush
from itertools import product

from ..oracle.cut import Allocation, Certificate, FREE, minimum
from ..oracle.graph import LimitExceeded, meetings
from .sink import _explore
from .spoke_cut import SpokeCut, _initial


def _citations(s, t, value, left, right, facts, excluded):
    """Offer all grounded or ungrounded chronological premises except exclusions."""
    a, end_a = left
    b, end_b = right
    for xs, ys, i, j in ((a, {t: 0}, end_a, 0), ({s: 0}, b, 0, end_b), (a, b, end_a, end_b)):
        if not xs or not ys:
            continue
        if value:
            for u, v in product(xs, ys):
                if facts.get((u, v)) and (u, v) not in excluded:
                    yield xs[u], ys[v], ((u, v),)
        elif i is not None and j is not None:
            needs = tuple(product(xs, ys))
            if all(facts.get(p) is False and p not in excluded for p in needs):
                yield i, j, needs


def _obstruction(pending, proved=None):
    """Remove provable demands by forward chaining. Return one remaining sink."""
    active, waiting, queued = set(pending), defaultdict(list), deque()
    for v, clauses in pending.items():
        for deps in clauses:
            unresolved = [p for p in deps if p in active]
            if not unresolved:
                queued.append(v)
                break
            # A shared counter per alternative tracks its outstanding facts.
            counter = [v, len(unresolved)]
            for p in unresolved:
                waiting[p].append(counter)
    while queued:
        v = queued.popleft()
        if v in active:
            active.remove(v)
            if proved is not None:
                proved.append(v)
            for counter in waiting[v]:
                counter[1] -= 1
                if not counter[1]:
                    queued.append(counter[0])
    if not active:
        return ()

    def links(v, _):
        return None, (p for deps in pending[v] for p in deps if p in active)

    _, block = _explore(min(active), links)
    if len(block) < 2:
        raise ArithmeticError("unexpected self-citation or missing premise")
    return tuple(block)


class GroundCut(SpokeCut):
    """Use a valid ordinary paired trace as a starting feasible upper bound."""

    def _relaxed(self, forbid, recover):
        windows = {k: _initial(p, self.width) for k, p in self.profiles.items()}
        demands, extras = {}, {}
        for pair, value in self.answers.items():
            if pair in self.free:
                demands[pair] = FREE
                continue
            s, t = pair
            f, r = self.profiles["f", s], self.profiles["r", t]
            a, b = windows["f", s], windows["r", t]
            self.probes += min(len(f.arrivals), len(r.arrivals)) + (len(a[0])+1)*(len(b[0])+1)-1
            if self.probes > self.budget.intersections:
                raise LimitExceeded("intersection_checks")
            shared = ()
            if value:
                shared = (meetings(f, r) if len(f.arrivals) <= len(r.arrivals)
                          else ((i, j) for j, i in meetings(r, f)))
            x = f.bounds(t, self.work+1)[0]
            y = r.bounds(s, self.work+1)[0]
            physical = Certificate.witnesses(x, y, shared)
            options = [(i, j, deps) for i, j, deps in _citations(
                s, t, value, a, b, self.answers, forbid.get(pair, ())) if not physical.decided(i, j)]
            if options:
                extras[pair] = physical, options
                demands[pair] = Certificate.witnesses(x, y, [
                    *physical.points, *((i, j) for i, j, _ in options)])
            else:
                demands[pair] = physical
        plan = minimum(demands, solver=self.solver)
        for role, lengths in (("f", plan.forward), ("r", plan.reverse)):
            if any(length and self.profiles[role, v].length < length for v, length in lengths.items()):
                return plan, None
        pending = {}
        for (s, t), (physical, options) in extras.items():
            x, y = plan.forward[s], plan.reverse[t]
            if not physical.decided(x, y):
                supported = [deps for i, j, deps in options if i <= x and j <= y]
                if not supported:
                    raise ArithmeticError("a relaxed plan lacks a witness")
                pending[s, t] = supported
        proved = [] if recover is not None else None
        block = _obstruction(pending, proved)
        if not block and recover is not None:
            order = [p for p in self.answers if p not in pending]
            order.extend(proved)
            recover(plan, order)
        return plan, block

    def solve(self, *, max_branches=64, max_frontier=4096, recover=None):
        """Optionally expose each fully witnessed allocation and one legal order."""
        if self.rule != "both":
            raise ValueError("order search requires both citation families")
        if any(type(n) is not int or n < 1 for n in (max_branches, max_frontier)):
            raise ValueError("expected positive search budgets")
        if not self.work:
            if self.answers.keys() != self.free:
                raise ValueError("an empty trace must consist of free rows")
            if recover is not None:
                recover(Allocation({s: 0 for s, _ in self.answers}, {t: 0 for _, t in self.answers}),
                        list(self.answers))
        upper, frontier, history = self.work, [(0, 0, {})], []
        branches = serial = 0
        reason = None
        while frontier and frontier[0][0] < upper:
            if branches == max_branches:
                reason = "branches"
                break
            inherited, _, forbidden = heappop(frontier)
            branches += 1
            while inherited < upper:
                if len(history) >= self.budget.passes:
                    reason = "passes"
                    break
                try:
                    plan, block = self._relaxed(forbidden, recover)
                except LimitExceeded as error:
                    reason = str(error)
                    break
                if plan.cost < inherited:
                    raise ArithmeticError("a strengthened relaxation lost its lower bound")
                inherited = plan.cost
                step = dict(cost=inherited, branch=branches, extra_events=self.spent,
                            probes=self.probes, conflict=None if block is None else len(block))
                history.append(step)
                if inherited >= upper:
                    break
                if block is None:
                    if not self.refine(plan, upper):
                        reason = "extra_events"
                        break
                    continue
                if not block:
                    upper = plan.cost
                    break
                if len(frontier)+len(block) > max_frontier:
                    reason = "frontier"
                    break
                # Whichever member grounds first cannot use a premise in this block.
                members = frozenset(block)
                for v in block:
                    old = forbidden.get(v, frozenset())
                    if members <= old:
                        raise ArithmeticError("a branch made no progress")
                    serial += 1
                    excluded = old | members if old else members
                    heappush(frontier, (inherited, serial, forbidden | {v: excluded}))
                break
            if reason:
                heappush(frontier, (inherited, serial+1, forbidden))
                break
        lower = min(upper, frontier[0][0]) if frontier else upper
        return dict(work=self.work, lower=lower, upper=upper, exact=lower == upper,
                    branches=branches, history=history, extra_events=self.spent,
                    probes=self.probes, stopped=reason or "exact")
