"""A variable number of unresolved reverse classes with live packed ordinals."""
from .guarded_graph import checked
from .guarded_holes import Completion
from .guarded_mask import Mask
from .guarded_support import Tracker


class Windows(Tracker):
    """Before admission track held slots. On admission encode the complement."""
    def __init__(self, tapes, factor, stats, budget, encoding):
        super().__init__("sketch", tapes, factor.by_owner, stats, budget)
        self.slots = factor.slots
        self.encoding = encoding

    def _missing(self, v):
        for slot in self.slots:
            self.s["slot_memberships"] += 1
            if v not in self.tapes[slot.owner].seen:
                yield slot.rank

    def _uncovered(self, v, represented):
        return len(self.slots)-represented

    def _install(self, v, support, represented):
        if support < self.need:
            self._write(v, support, represented)
            return
        missing = self._uncovered(v, represented)
        self.s["mask_entries"] += 1
        self.s["mask_initial"] += missing
        it = self._missing(v) if missing else ()
        mask = Mask(len(self.slots), missing, it, self.s, mode=self.encoding)
        self._write(v, support, mask)

    def _promote(self, v):
        self.s["nominated"] += 1
        support = represented = 0
        for key, tape in self.tapes.items():
            self.s["support_memberships"] += 1
            if v in tape.seen:
                self.s["support_ranks"] += 1
                support += 1
                represented += len(self.classes[key])
        self._install(v, support, represented)

    def _update(self, v, key, prior):
        support, code = prior
        group = self.classes[key]
        self.s["support_ranks"] += 1
        if support < self.need:
            self._install(v, support+1, code+len(group))
        else:
            for slot in group:
                code.erase(slot.rank)
            self._write(v, support+1, code)

    def witness(self, v):
        self.s["offer_probes"] += 1
        state = self.exact.get(v)
        if state is not None and state[0] >= self.need:
            return state[1]
        return None


class Window(Completion):
    """Choose the held witness with fewest missed slots, breaking ties by ID."""
    _visit = Completion._ordinary_cell
    tracker = Windows

    def __init__(self, *args, budget=None, slack=1, encoding="auto", **kwargs):
        super().__init__(*args, budget=0, **kwargs)
        q = len(self.p.b.mass)
        if budget is None:
            budget = q//2
        if not 0 <= budget <= q//2 or slack < 1:
            raise ValueError("bad gap or repayment allowance")
        self.slack = slack
        self.enabled = self.enabled and self.meeting and budget > 0
        self.s["summary_words"] = 0
        self.support = None
        if self.enabled:
            self.support = self.tracker(self.tapes[1], self.p.b, self.s, budget, encoding)

    def _consider(self, v, reverse):
        if self.stop or self.held is not None and self.held.count == 0:
            return
        mask = self.support.witness(v)
        if mask is None:
            return
        if reverse:
            self.s["bridge_memberships"] += 1
            if v not in self.front.seen:
                return
        if self.held is None or (mask.count, v) < (self.held.count, self.label):
            self.s["holders"] += 1
            self.held, self.label = mask, v

    def _begin(self, row, f):
        self.stop, self.held, self.front = False, None, f
        promoted = super()._begin(row, f)
        if promoted and self.support.exact:
            for v in f.seen:
                self.s["alias_rescans"] += 1
                self._consider(v, False)
        return promoted

    def updated(self, side, tape, vertex, owner, fresh):
        if fresh and self.support:
            if side:
                self.support.insert(tape, vertex)
            else:
                self.s["forward_fresh"] += 1
            self._consider(vertex, side)

    def _reserve(self, col):
        return 1

    def _suffix(self, f, col):
        self.s["bridge_checks"] += 1
        if self.held is None:
            return None
        live = self.held.count
        left = len(self.p.b.slots)-col.rank
        if self.slack*(left-live-self._reserve(col)) < live:
            self.s["mask_declined"] += 1
            return None
        self.s["mask_rows"] += 1
        self.s["mask_slots"] += left
        self.s["mask_load"] += live
        return self.held, col.rank

    def _charge(self, row, f, rank):
        slot = self.p.b.slots[rank]
        if self.p.payer(row.owner, slot.owner) != (row.rank, rank):
            return 0
        if f.done:
            self.s["final_tests"] += 1
            negative = slot.owner not in f.first
        else:
            self.s["reverse_clocks"] += 1
            r = self.tapes[1][slot.owner]
            self.s["final_tests"] += int(r.done)
            negative = r.done and row.owner not in r.first
        if negative:
            self.s["debit_payments"] += 1
            return self.p.due(row.owner, slot.owner)
        return 0

    def _settle(self, row, f, mask, start):
        # Keep the chosen label fixed, but let later reverse insertions erase
        # holes from this very walk. No other class can become an obligation.
        self.stop = True
        live = mask.count
        for rank in mask:
            if f.done:
                break
            if rank >= start:
                self.s["attempts"] += 1
                self._ordinary_cell(row, self.p.b.slots[rank])
        if f.done:
            if len(f.first) < self.support.need:
                raise ArithmeticError("completed tape lost a certified class")
            self.s["closed_load"] += live
        else:
            self.s["open_load"] += live
        debit = sum(self._charge(row, f, rank) for rank in mask)
        return checked(self._full(row)-debit)
