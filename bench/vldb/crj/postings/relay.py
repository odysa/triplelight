"""Independent retained-cursor reference for the opt-in relay and assist schedules."""
from dataclasses import dataclass
from itertools import islice

from ..oracle.graph import Cursor, LimitExceeded
from ..oracle.replay import verdict

INTERVALS = {"assist-paired": 1, "assist-meeting": 1, "assist-half": 2, "assist-quarter": 4}
RESIDUAL = ("closure-paired", "closure-meeting", "relay-paired", "relay-meeting")
GUARDED = {"guarded": 1, "guarded4": 4, "guarded16": 16}
WINDOW = {"frontier4": 4, "frontier16": 16, **dict.fromkeys(GUARDED, 4)}
CITED = {"cited4": 4, "cited16": 16, "guarded-cited": 4}
PACE = INTERVALS | GUARDED | {"guarded-cited": 1}


class Search(Cursor):
    first = None
    deferred_return = None
    exposures = 0

    def advance(self):
        vertex = self.pending[0]
        fresh = self.root not in self.arrived
        neighbor = self.step()
        if neighbor is None:
            if vertex == self.deferred_return:
                self.deferred_return = None
        elif neighbor == self.root:
            if fresh:
                # The retained linked queue records a real return. It is
                # skipped at the preceding end, never expanded a second time.
                self.deferred_return = self.pending[-1]
        elif self.first is None:
            self.first = neighbor
        return neighbor

    def sole(self):
        return len(self.pending) == 1 and self.deferred_return is None


@dataclass
class Counters:
    sources: int = 0
    targets: int = 0
    rounds: int = 0
    events: int = 0
    edges: int = 0
    exposures: int = 0
    assisted: int = 0
    relayed: int = 0
    sealed: int = 0
    citation_miss: int = 0
    citation_no: int = 0
    citation_yes: int = 0
    unopened_misses: int = 0

    def advance(self, search, limit):
        if self.events >= limit:
            raise LimitExceeded("online_events")
        self.events += 1
        neighbor = search.advance()
        self.edges += neighbor is not None
        return neighbor

    def check(self, interval, basic, augmented):
        r = self.rounds
        if (self.events != 2*r + self.assisted or r > basic
                or self.assisted > 2*(max(0, r-1)//interval)
                or (r and r > 1 + interval*(augmented-1))):
            raise ArithmeticError("pace or competitive bound violated")

    def cite(self, verdict):
        if verdict is None:
            self.citation_miss += 1
        elif verdict:
            self.citation_yes += 1
        else:
            self.citation_no += 1


class Side:
    def __init__(self, adjacency, reverse, earlier):
        self.adjacency = adjacency
        self.reverse = reverse
        self.earlier = earlier
        self.roots = {}
        self.guard = None

    def open(self, root):
        if root not in self.roots:
            self.roots[root] = Search(root, self.adjacency)
        return self.roots[root]

    def remember(self, root):
        if root.done and root.arrived and (not self.guard or len(root.arrived) > len(self.guard.arrived)):
            self.guard = root

    def frontier(self, search, goal, width, counts):
        # The logical pending queue already omits returns to the seed.
        covered = len(search.pending) <= width
        guard = self.guard if self.guard and not self.guard.seen(goal) else None
        for v in islice(search.pending, width):
            helper = self.roots.get(v) if v != search.root else None
            if helper and goal in helper.arrived:
                return "relay", True
            if (helper and helper.done) or (guard and guard.seen(v)):
                continue
            if self.earlier is not None and v != search.root:
                verdict = self.earlier.get((goal, v) if self.reverse else (v, goal))
                if helper is None:
                    if verdict is not None:
                        raise ArithmeticError("prior verdict without an opened principal")
                    counts.unopened_misses += 1
                counts.cite(verdict)
                if verdict is not None:
                    if verdict:
                        return "relay", True
                    continue
            covered = False
        return ("seal", False) if covered else None

    def residual(self, search, goal, relay):
        head = search.pending[0]
        partner = self.roots.get(head) if relay and head != search.root else None
        if partner:
            if goal in partner.arrived:
                return "relay", True
            if search.sole() and partner.done:
                return "seal", False
        if self.guard and search.sole() and self.guard.seen(head) and not self.guard.seen(goal):
            return "seal", False
        return None

    def indirect(self, principal, goal):
        helper = self.roots.get(principal.first)
        return helper and goal in helper.arrived

    def assist(self, principal, interval, counts, limit):
        if principal.first is None:
            return
        helper = self.open(principal.first)
        if not helper.done:
            counts.exposures += 1
            helper.exposures += 1
            if helper.exposures % interval == 0:
                counts.assisted += 1
                counts.advance(helper, limit)
                self.remember(helper)


def run(graph, rows, plus, inverse, strategy, *, limit=2_000_000):
    if strategy not in (*RESIDUAL, *INTERVALS, *WINDOW, *CITED):
        raise ValueError("unknown relay schedule")
    counts = Counters()
    answers = {}
    earlier = answers if strategy in CITED else None
    a, b = graph.orient(inverse)
    forward, reverse = Side(a, False, earlier), Side(b, True, earlier)
    interval = PACE.get(strategy)
    width = WINDOW.get(strategy, CITED.get(strategy))
    meeting = not strategy.endswith("-paired")
    relay = strategy.startswith("relay-")
    for s, t in dict.fromkeys(rows):
        f, r = forward.open(s), reverse.open(t)
        zero = graph.free(s, t, plus)
        if zero is not None:
            answers[s, t] = zero
            continue
        met = meeting and not f.arrived.isdisjoint(r.arrived)
        left = right = True
        while (answer := verdict(f, r, met)) is None:
            if width:
                if left and (answer := forward.frontier(f, t, width, counts)) is not None:
                    break
                if right and (answer := reverse.frontier(r, s, width, counts)) is not None:
                    break
            elif not interval:
                if left and (answer := forward.residual(f, t, relay)) is not None:
                    break
                if right and (answer := reverse.residual(r, s, relay)) is not None:
                    break
            if interval:
                if forward.indirect(f, t) or reverse.indirect(r, s):
                    answer = "relay", True
                    break
                forward.assist(f, interval, counts, limit)
                reverse.assist(r, interval, counts, limit)
            counts.rounds += 1
            x, y = counts.advance(f, limit), counts.advance(r, limit)
            if not interval or width:
                left, right = x is None, y is None
                if left:
                    forward.remember(f)
                if right:
                    reverse.remember(r)
            met = meeting and ((x is not None and r.seen(x)) or (y is not None and f.seen(y)))
        counts.sealed += answer[0] == "seal"
        counts.relayed += answer[0] == "relay"
        answers[s, t] = answer[1]
    counts.sources, counts.targets = len(forward.roots), len(reverse.roots)
    return counts, answers
