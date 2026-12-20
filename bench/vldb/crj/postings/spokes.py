"""Paired reachability using only fixed endpoint prefixes and earlier verdicts."""
from dataclasses import dataclass

from ..oracle.graph import Cursor, LimitExceeded
from ..oracle.replay import verdict


@dataclass
class Counts:
    rounds: int = 0
    edges: int = 0
    events: int = 0
    relayed: int = 0
    sealed: int = 0
    rect_yes: int = 0
    rect_no: int = 0
    citation_yes: int = 0
    citation_no: int = 0
    citation_miss: int = 0


class Seed(Cursor):
    """Keep the first w non-seed neighbors. A truncated list cannot close."""

    def __init__(self, root, adj):
        super().__init__(root, adj)
        self.first = []
        self.truncated = False
        self.complete = False

    def advance(self, width):
        at_seed = self.pending[0] == self.root
        v = self.step()
        if at_seed:
            if v is None:
                self.complete = bool(self.first) and not self.truncated
                return v, self.complete
            if v != self.root:
                if len(self.first) < width:
                    self.first.append(v)
                    return v, True
                self.truncated = True
        return v, False


class _Pivot:
    """An unknown entry permanently rules out its corresponding negative cover."""

    def __init__(self, sources, targets, answers, counts, rule):
        self.sources = sources
        self.targets = targets
        self.answers = answers
        self.counts = counts
        self.rule = rule
        self.x = self.y = 0
        self.possible = [rule != "cross", rule != "cross", rule != "axis"]

    def test(self, u, v, kind):
        if u == v or u not in self.sources or v not in self.targets:
            self.possible[kind] = False
            return False
        value = self.answers.get((u, v))
        if value:
            self.counts.citation_yes += 1
            self.counts.relayed += 1
            self.counts.rect_yes += kind == 2
            return True
        if value is None:
            self.counts.citation_miss += 1
            self.possible[kind] = False
        else:
            self.counts.citation_no += 1
        return False

    def axis(self, f, r):
        for u in f.first[self.x:]:
            if self.test(u, r.root, 0):
                return True
        for v in r.first[self.y:]:
            if self.test(f.root, v, 1):
                return True
        return False

    def cross(self, f, r):
        for i, u in enumerate(f.first):
            for v in r.first[self.y if i < self.x else 0:]:
                if self.test(u, v, 2):
                    return True
        return False

    def decide(self, f, r):
        if self.rule != "cross" and self.axis(f, r):
            return "relay", True
        if self.rule != "axis" and self.cross(f, r):
            return "relay", True
        self.x, self.y = len(f.first), len(r.first)
        if (f.complete and self.possible[0]) or (r.complete and self.possible[1]):
            self.counts.sealed += 1
            return "seal", False
        if f.complete and r.complete and self.possible[2]:
            self.counts.sealed += 1
            self.counts.rect_no += 1
            return "seal", False
        return None


def run(graph, rows, plus, inverse, width, *, rule="both", limit=2_000_000):
    if type(width) is not int or width < 1:
        raise ValueError("expected a positive integral spoke width")
    if rule not in ("both", "axis", "cross"):
        raise ValueError("expected both, axis or cross")
    forward, reverse = graph.orient(inverse)
    sources, targets, answers = {}, {}, {}
    paid = {}
    counts = Counts()
    for s, t in rows:
        if (s, t) in answers:
            continue
        if s not in sources:
            sources[s] = Seed(s, forward)
        if t not in targets:
            targets[t] = Seed(t, reverse)
        f, r = sources[s], targets[t]
        zero = graph.free(s, t, plus)
        if zero is not None:
            answers[s, t] = zero
            continue
        pivot = _Pivot(sources, targets, answers, counts, rule)
        met = not f.arrived.isdisjoint(r.arrived)
        changed = True
        while (proof := verdict(f, r, met)) is None:
            if changed and (proof := pivot.decide(f, r)) is not None:
                break
            if counts.events+2 > limit:
                raise LimitExceeded("spoke_events")
            x, new_x = f.advance(width)
            y, new_y = r.advance(width)
            counts.rounds += 1
            counts.events += 2
            counts.edges += (x is not None) + (y is not None)
            changed = new_x or new_y
            met = (x is not None and x in r.arrived) or (y is not None and y in f.arrived)
        answers[s, t] = proof[1]
    for role, cursors in (("f", sources), ("r", targets)):
        paid.update({(role, root): c.length for root, c in cursors.items()})
    return counts, answers, paid
