"""A dense reference for the moving hyperedge price and exactly ordered open cells."""
from collections import Counter
from fractions import Fraction
from math import inf

from .witness_index import Roster


class Watch:
    def __init__(self, graph):
        self.graph, self.known = graph, graph.known
        self.nodes = getattr(graph, "nodes", None)
        self.log = []

    def stream(self, side, root):
        for vertex, done in self.graph.stream(side, root):
            self.log.append((side, root, vertex, done))
            yield vertex, done


class Price:
    """Full all-to-all min-plus transitions. Never called by the online owner policy."""
    def __init__(self):
        self.minimum = 0
        self.fair = Fraction(0)
        self.maximum = 1
        self.work = Counter()

    def advance(self, previous, old, new, seen, head):
        self.work["roles"] += 1
        if not old:
            if previous:
                raise ArithmeticError("ledger without owner")
            return None
        if previous is None:
            previous = {v: int(v != old[0]) for v in old}
            self.work["initial_states"] += len(old)
        if list(previous) != list(old):
            raise ArithmeticError("missing dynamic state")
        self.maximum = max(self.maximum, len(old))
        cheapest = min(previous.values())
        if previous[head] != cheapest:
            raise ArithmeticError("policy lost all minimizing heads")
        best = [v for v in old if previous[v] == cheapest]
        self.work["states"] += len(old)
        hits = {v for v in old if v in seen}
        self.work["memberships"] += len(old)
        self.fair += len(hits)-Fraction(sum(v in hits for v in best), len(best))
        self.work["fair_tests"] += len(best)
        after = {}
        for chosen in new:
            candidate = inf
            for origin in old:
                charge = max(len(hits)-int(origin in hits), int(origin != chosen))
                candidate = min(candidate, previous[origin]+charge)
                self.work["transitions"] += 1
            after[chosen] = candidate
        delta = min(after.values())-cheapest
        self.minimum += delta
        self.work["extra"] += max(0, len(hits)-1)
        self.work["tail"] += len(hits)-int(head in hits)
        if self.fair*self.maximum > (2*self.maximum-1)*self.minimum:
            raise ArithmeticError("randomized expectation bound")
        return after


class Audit(Roster):
    def __init__(self, *args, audit, **kwargs):
        self.audit = audit
        self.history = {}
        super().__init__(*args, **kwargs)

    def open(self, fresh, star):
        self.fresh, self.star = fresh, star
        self.frozen = {j: (tuple(t.seen), self.head[j]) for j, t in enumerate(self.tapes)
                       if self.live[j]}
        self.claimed = set()
        super().open(fresh, star)

    def take(self, mask):
        self._verify()
        seen = self.fresh.seen
        expected = self.n
        for j, (old, _) in self.frozen.items():
            target = self.tapes[j].key
            if (j in self.claimed or self.star and target == self.fresh.key
                    or (self.by_root or self.seed) and self.fresh.key in old
                    or self.by_arrival and target in seen
                    or self.mode != "off" and any(v in seen for v in old)):
                continue
            expected = j
            break
        actual = super().take(mask)
        if actual != expected:
            raise ArithmeticError(("changed order", expected, actual, self.frozen))
        self.claimed.add(actual)
        self.audit.work["minima"] += 1
        return actual

    def _verify(self):
        top = self.buckets.top
        minima = set()
        for label, group in self.buckets.groups.items():
            if any(self.head[j] != label or not self.placed[j] for j in group.items):
                raise ArithmeticError("wrong bucket")
            if label not in self.buckets.hidden:
                minima.add(min(group.items))
            self._validate_heap(group)
        self._validate_heap(top)
        if minima != set(top.items):
            raise ArithmeticError("uncovered minimum missing")
        self.audit.work["heap_snapshots"] += 1

    @staticmethod
    def _validate_heap(heap):
        if ({v: i for i, v in enumerate(heap.items)} != heap.position
                or any(i and heap.items[(i-1)//2] >= v for i, v in enumerate(heap.items))):
            raise ArithmeticError("invalid indexed heap")

    def close(self):
        if self.clock:
            exposed = set(self.fresh.seen)
            if self.seed:
                exposed.add(self.fresh.key)
            for j, (old, head) in self.frozen.items():
                new = tuple(self.tapes[j].seen)
                self.history[j] = self.audit.advance(
                    self.history.get(j), old, new, exposed, head)
        super().close()
        self._verify()
        if self.mode != "off":
            for j, old in enumerate(self.tapes):
                if self.live[j]:
                    actual = {v: out[j] for v, out in self.out.items() if j in out}
                    if self.head[j] is not None:
                        actual[self.head[j]] = self.ordinal[j]
                    if actual != {v: i for i, v in enumerate(old.seen, 1)}:
                        raise ArithmeticError("missing label or wrong incidence ordinal")
