"""Independent retained-cursor reference for the opt-in relay and assist schedules."""
from dataclasses import dataclass

from ..oracle.graph import Cursor, LimitExceeded
from ..oracle.replay import verdict

INTERVALS = {"assist-paired": 1, "assist-meeting": 1, "assist-half": 2, "assist-quarter": 4}
RESIDUAL = ("closure-paired", "closure-meeting", "relay-paired", "relay-meeting")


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
    rounds: int = 0
    events: int = 0
    edges: int = 0
    exposures: int = 0
    assisted: int = 0
    relayed: int = 0
    sealed: int = 0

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


class Side:
    def __init__(self, adjacency):
        self.adjacency = adjacency
        self.roots = {}
        self.guard = None

    def open(self, root):
        if root not in self.roots:
            self.roots[root] = Search(root, self.adjacency)
        return self.roots[root]

    def remember(self, root):
        if root.done and root.arrived and (not self.guard or len(root.arrived) > len(self.guard.arrived)):
            self.guard = root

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


def run(graph, rows, plus, inverse, strategy, *, limit=2_000_000):
    if strategy not in (*RESIDUAL, *INTERVALS):
        raise ValueError("unknown relay schedule")
    forward, reverse = map(Side, graph.orient(inverse))
    counts = Counters()
    answers = {}
    interval = INTERVALS.get(strategy)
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
            if interval:
                if forward.indirect(f, t) or reverse.indirect(r, s):
                    answer = "relay", True
                    break
                forward.assist(f, interval, counts, limit)
                reverse.assist(r, interval, counts, limit)
            else:
                if left and (answer := forward.residual(f, t, relay)) is not None:
                    break
                if right and (answer := reverse.residual(r, s, relay)) is not None:
                    break
            counts.rounds += 1
            x, y = counts.advance(f, limit), counts.advance(r, limit)
            if not interval:
                left, right = x is None, y is None
                if left:
                    forward.remember(f)
                if right:
                    reverse.remember(r)
            met = meeting and ((x is not None and r.seen(x)) or (y is not None and f.seen(y)))
        counts.sealed += answer[0] == "seal"
        counts.relayed += answer[0] == "relay"
        answers[s, t] = answer[1]
    return counts, answers
