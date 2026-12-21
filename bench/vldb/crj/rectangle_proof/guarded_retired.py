"""Forget an exhausted target only if no demand-bearing source ever arrived."""
from .guarded_graph import checked
from .guarded_mask import Mask
from .guarded_window import Window, Windows


def _empty(tape):
    return tape.done and not tape.first


class Roster:
    """The original selection persists even when a negative class closes."""
    def _roster(self, factor, stats):
        self.s = stats
        self.mass, self.slots, self.classes = factor.mass, factor.slots, factor.by_owner
        self.closed, self.active = 0, None

    def _close(self, tape):
        if self.active is None:
            n = len(self.slots)
            self.active = Mask(n, n, range(n), self.s, mode="dense")
            self.s["roster_words"] = self.active.words
        group = self.classes[tape.key]
        self.closed += self.mass[tape.key]
        self.s["closed_classes"] += 1
        for slot in group:
            self.active.erase(slot.rank)
        return group


class _Remaining(Windows, Roster):
    def __init__(self, tapes, factor, stats, budget, encoding):
        super().__init__(tapes, factor, stats, budget, encoding)
        self._roster(factor, stats)

    def _missing(self, v):
        for slot in self.slots:
            self.s["retirement_tests"] += 1
            tape = self.tapes[slot.owner]
            if not _empty(tape):
                self.s["slot_memberships"] += 1
                if v not in tape.seen:
                    yield slot.rank

    def _uncovered(self, v, represented):
        if self.closed:
            return sum(1 for _ in self._missing(v))
        return super()._uncovered(v, represented)

    def retire(self, tape):
        group = self._close(tape)
        # Even a full pass per retirement costs O(R) in total. An endpoint
        # can close once. At most R/ceil((q-g)/2) labels are ever tracked.
        for v, (support, mask) in self.exact.items():
            self.s["retirement_entries"] += 1
            if support >= self.need:
                self.s["retirement_memberships"] += 1
                if v not in tape.seen:
                    for slot in group:
                        mask.erase(slot.rank)


class Retired(Window):
    """Global negative roster and sparse masks share the same original order."""
    tracker = _Remaining

    def updated(self, side, tape, vertex, owner, fresh):
        if self.support and side and vertex is None:
            self.s["end_tests"] += 1
            if _empty(tape):
                self.support.retire(tape)
        else:
            super().updated(side, tape, vertex, owner, fresh)

    def _full(self, row):
        if not self.support.closed:
            return super()._full(row)
        a, b = self.p.a, self.p.b
        owner = row.owner
        initial = a.first[owner]
        promoted = 0
        if owner in a.extra:
            self.s["promotion_lookups"] += 1
            t = b.slots[b.literal[initial]].owner
            if not _empty(self.tapes[1][t]):
                promoted = self.p.due(owner, t)
        if initial != row.literal:
            return promoted
        diagonal = 0
        for t, w in self.p.diag.get(owner, {}).items():
            self.s["completion_diagonal"] += 1
            if not _empty(self.tapes[1][t]):
                diagonal += w
        return checked(a.mass[owner]*(self.mass-self.support.closed)-diagonal-promoted)

    def _complete_row(self, row):
        if self.support.active is None:
            return super()._complete_row(row)
        total = self.total
        f = self.tapes[0][row.owner]
        changed = self._begin(row, f)
        raw = 0
        slots = self.p.b.slots
        for rank in self.support.active:
            if changed:
                # Test the ordinary fold at the original next slot, even
                # when permanent negatives have moved the live position.
                if self._fold(row, slots[raw]):
                    return
                debts = self._suffix(f, slots[rank])
                if debts is not None:
                    self.total = total+self._settle(row, f, *debts)
                    return
            changed = self._ordinary_cell(row, slots[rank])
            raw = rank+1
