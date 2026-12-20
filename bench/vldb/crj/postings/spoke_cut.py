"""Exact prefix cut with prior verdicts as immutable bridge and exclusion facts."""
from ..oracle.cut import FREE, Certificate, minimum
from ..oracle.graph import LimitExceeded, meetings
from ..prefixes.refine import Budget, Inspection, Prefix


def _initial(profile, width):
    """Reconstruct only the delivered part of the seed list from arrival ranks."""
    cursor = profile.cursor
    closed = cursor.done or cursor.pending[0] != profile.root
    end = len(cursor.adjacency.get(profile.root, ()))+1 if closed else None
    first = {}
    for v, rank in profile.arrivals.items():
        if end is not None and rank >= end:
            break
        if v != profile.root:
            if len(first) == width:
                end = None  # overfull, so never available as a negative cut
                break
            first[v] = rank
    return first, end


def _witnesses(f, r, left, right, earlier, rule):
    """Construct threshold points without using the online proof evaluator."""
    x, done_x = left
    y, done_y = right
    if len(f.arrivals) <= len(r.arrivals):
        yield from meetings(f, r)
    else:
        yield from ((i, j) for j, i in meetings(r, f))
    # Three disjoint kinds of positive bridges. The same lookup also
    # checks whether the entire corresponding set certified a negative.
    xs, ys = {f.root: 0}, {r.root: 0}
    eligible = []
    if rule != "cross":
        eligible.extend(((x, ys, done_x, 0), (xs, y, 0, done_y)))
    if rule != "axis":
        eligible.append((x, y, done_x, done_y))
    for a, b, i, j in eligible:
        covered = i is not None and j is not None
        for u, h in a.items():
            for v, k in b.items():
                verdict = earlier.get((u, v))
                if verdict is not False:
                    covered = False
                    if verdict:
                        yield h, k
        if covered and a and b:
            yield i, j


class SpokeCut(Inspection):
    """Reuse geometric refinement. No unseen seed completion earns a negative."""

    def __init__(self, graph, answers, inverse, width, free, paid, budget=Budget(), solver=None, *, rule="both"):
        if type(width) is not int or width < 1:
            raise ValueError("expected a positive integral width")
        self.width = width
        if rule not in ("both", "axis", "cross"):
            raise ValueError("expected both, axis or cross")
        self.rule = rule
        self.solver = solver
        self.budget = budget
        self.work = sum(paid.values())
        self.free = free
        self.answers = answers
        if len(answers) > budget.pairs or self.work > budget.events:
            raise LimitExceeded("spoke_inputs")
        self.profiles = {}
        self.spent = self.probes = 0
        adjacency = dict(zip("fr", graph.orient(inverse)))
        for key, rank in paid.items():
            role, root = key
            profile = self.profiles[key] = Prefix(root, adjacency[role])
            profile.read(rank)
            if profile.length != rank:
                raise ValueError("event count exceeds prefix length")

    def certificates(self):
        windows = {k: _initial(p, self.width) for k, p in self.profiles.items()}
        earlier = {}
        for pair, answer in self.answers.items():
            if pair in self.free:
                yield pair, FREE, FREE
            else:
                s, t = pair
                f, r = self.profiles["f", s], self.profiles["r", t]
                left, right = windows["f", s], windows["r", t]
                self.probes += min(len(f.arrivals), len(r.arrivals)) + (1+len(left[0]))*(1+len(right[0]))-1
                if self.probes > self.budget.intersections:
                    raise LimitExceeded("spoke_probes")
                shared = list(_witnesses(f, r, left, right, earlier, self.rule))
                a, top_a = f.bounds(t, self.work+1)
                b, top_b = r.bounds(s, self.work+1)
                lo = Certificate.witnesses(a, b, shared)
                hi = Certificate.witnesses(top_a, top_b, shared)
                yield pair, lo, hi if lo != hi else lo
            earlier[pair] = answer

    def cuts(self):
        optimistic, witnessed = {}, {}
        for pair, lo, hi in self.certificates():
            optimistic[pair], witnessed[pair] = lo, hi
        low = minimum(optimistic, solver=self.solver)
        high = low if optimistic == witnessed else minimum(witnessed, solver=self.solver)
        return low, high
