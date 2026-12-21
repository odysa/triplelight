"""Find labels missing on a bounded number of retained reverse classes."""
from collections import Counter


FROZEN = {"first": 1, "pair": 2}
RULES = (*FROZEN, "table", "sketch")


class Tracker:
    """Cumulative updates are distinct (class, positive literal) incidences.

    The sketch replays retained reverse prefixes at geometric growth points.
    Exact tracking begins with one membership test per class for a nominee.
    """
    def __init__(self, rule, tapes, classes, stats, budget):
        if rule not in RULES or budget < 0 or len(classes) <= budget:
            raise ValueError("bad reverse policy or class denominator")
        self.rule, self.freeze = rule, FROZEN.get(rule)
        self.tapes, self.classes = tapes, classes
        self.q, self.budget = len(classes), budget
        self.need = self.q-budget
        self.threshold = (self.need+1)//2
        self.s = stats if stats is not None else Counter()
        self.limit = self.size = self.n = 0
        self.weak, self.exact = {}, {}

    def _write(self, v, count, code):
        self.exact[v] = count, code
        self.s["owner_writes"] += 1
        self.s["owner_records"] = len(self.exact)
        if count == self.need:
            self.s["qualified"] += 1
        if count == self.q:
            self.s["universal"] += 1

    def offer(self, v):
        if self.freeze and len(self.exact) < self.freeze:
            self.s["offers"] += 1
            if v not in self.exact:
                self._promote(v)
                return True
        return False

    def _sample(self, v):
        self.s["weak_probes"] += 1
        count = self.weak.get(v, 0)
        if count == 0 and len(self.weak) == self.size:
            self.s["cancellations"] += 1
            self.s["cancel_reads"] += self.size
            self.weak = {item: x-1 for item, x in self.weak.items() if x > 1}
            self.s["cancel_copies"] += len(self.weak)
        elif count+1 == self.threshold:
            if count:
                del self.weak[v]
                self.s["weak_erases"] += 1
            self._promote(v)
        else:
            self.weak[v] = count+1
            self.s["weak_writes"] += 1
            self.s["weak_peak"] = max(self.s["weak_peak"], len(self.weak))

    def _rebuild(self):
        self.limit = max(2*self.need, 2*self.limit)
        self.size = 2*self.limit//self.need
        self.s["phase_limit"] = self.limit
        self.s["weak_capacity"] = self.size
        self.s["resets"] += 1
        self.s["weak_drops"] += len(self.weak)
        self.weak.clear()
        for tape in self.tapes.values():
            self.s["replayed_classes"] += 1
            for v in tape.seen:
                self.s["replayed_entries"] += 1
                if v not in self.exact:
                    self._sample(v)

    def prime(self):
        """Activate the sketch from the already retained reverse prefixes."""
        if self.n or self.rule != "sketch":
            raise ValueError("priming requires a fresh sketch")
        self.s["resume_classes"] += len(self.tapes)
        self.n = sum(len(t.seen) for t in self.tapes.values())
        self.s["resume_entries"] += self.n
        if self.n >= self.need:
            self.limit = self.n
            self._rebuild()

    def insert(self, tape, v):
        """Called immediately after the new occurrence entered tape.seen."""
        self.n += 1
        self.s["reverse_fresh"] += 1
        if self.freeze and not self.exact or self.rule == "sketch" and self.n < self.need:
            return
        self.s["owner_probes"] += 1
        prior = self.exact.get(v)
        if prior is not None or self.rule == "table":
            self._update(v, tape.key, prior)
        if self.rule != "sketch":
            return
        if self.n > self.limit:
            self._rebuild()
        elif prior is None:
            self._sample(v)


class Support(Tracker):
    """One-gap XOR or two-gap tuple on the shared nomination policy."""
    def __init__(self, rule, tapes, classes, total_xor, stats=None, budget=1):
        if budget not in (1, 2):
            raise ValueError("requires one or two omissions")
        super().__init__(rule, tapes, classes, stats, budget)
        self.total_xor = total_xor

    def _promote(self, v):
        self.s["nominated"] += 1
        count = code = 0
        gaps = []
        for key, tape in self.tapes.items():
            self.s["support_memberships"] += 1
            if v in tape.seen:
                count += 1
                if self.budget == 1:
                    self.s["support_ranks"] += 1
                    code ^= self.classes[key][0].rank
            elif self.budget == 2 and len(gaps) < self.budget:
                self.s["support_ranks"] += 1
                gaps.append(self.classes[key][0].rank)
        if self.budget == 2:
            code = tuple(gaps) if count >= self.need else None
        self._write(v, count, code)

    def _update(self, v, key, prior):
        count, code = prior or (0, 0)
        count += 1
        if self.budget == 1:
            self.s["support_ranks"] += 1
            code ^= self.classes[key][0].rank
        elif count < self.need:
            code = None
        elif count == self.need:
            self.s["gap_memberships"] += self.q
            self.s["support_ranks"] += self.budget
            code = tuple(self.classes[k][0].rank for k, t in self.tapes.items()
                         if v not in t.seen)
        else:
            self.s["gap_tests"] += len(code)
            self.s["support_ranks"] += 1
            rank = self.classes[key][0].rank
            code = tuple(i for i in code if i != rank)
        self._write(v, count, code)

    def holes(self, v):
        """None is ineligible, else first selection ordinals of absent classes."""
        if not self.exact:
            return None
        self.s["offer_probes"] += 1
        state = self.exact.get(v)
        if state is None or state[0] < self.need:
            return None
        if self.budget == 2:
            return state[1]
        if state[0] == self.q:
            return ()
        self.s["decoded"] += 1
        return (self.total_xor ^ state[1],)
