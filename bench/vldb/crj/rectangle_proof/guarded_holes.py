"""Replace a nearly complete guarded row using only a few outstanding owners."""
from math import isqrt

from .guarded_graph import MAX, checked
from .guarded_scan import Control


class Completion(Control):
    """The ordinary combined loop with one optional check before its next claim."""
    def __init__(self, *args, budget=1, **kwargs):
        super().__init__(*args, **kwargs)
        if budget not in (0, 1, 2):
            raise ValueError("unsupported owner budget")
        self.budget = budget
        self.enabled = self.active and self.combined
        if self.enabled:
            self._prepare(budget)

    def _prepare(self, budget):
        self.xor = self.first = self.second = 0
        self.mass = sum(self.p.b.mass.values())
        self.s["completion_mass_steps"] += len(self.p.b.mass)
        if (max(self.p.a.mass.values())*self.mass > MAX
                or budget == 2 and len(self.p.b.slots) >= 1 << 32):
            self.enabled = False
            self.s["completion_fallback"] += 1
            return
        self.s["summary_words"] = (1+budget if budget < 2 else 5)*len(self.p.a.mass)
        if budget:
            for group in self.p.b.by_owner.values():
                self.s["summary_initial"] += 1
                self.xor, self.first, self.second = self._update(
                    self.xor, self.first, self.second, group[0].rank)

    def _update(self, x, first, second, rank):
        if self.budget == 1:
            self.s["xor_steps"] += 1
            return x ^ rank, 0, 0
        self.s["moment_steps"] += 1
        return 0, first+rank, second+rank*rank

    def updated(self, side, tape, vertex, owner, fresh):
        if not self.enabled or side:
            return
        if vertex is None:
            self.s["summary_ends"] += 1
            tape.high = None
        elif owner is not None:
            labels = self.p.b.by_owner[owner]
            self.s["summary_lookups"] += 1
            self.s["summary_literals"] += len(labels)
            tape.high = max(getattr(tape, "high", 0) or 0, *(s.literal for s in labels))
            if self.budget:
                tape.summary = self._update(*getattr(tape, "summary", (0, 0, 0)), labels[0].rank)

    def _unknown(self, f, count):
        if not count:
            return ()
        x, first, second = getattr(f, "summary", (0, 0, 0))
        if self.budget == 1:
            return (self.xor ^ x,)
        total = self.first-first
        if count == 1:
            return (total,)
        self.s["square_roots"] += 1
        gap = isqrt(2*(self.second-second)-total*total)
        return ((total-gap)//2, (total+gap)//2)

    def _suffix(self, f, col):
        self.s["summary_checks"] += 1
        missing = len(self.p.b.mass)-len(f.first)
        if missing > self.budget or len(self.p.b.slots)-col.rank <= 2*missing+1:
            return None
        high = getattr(f, "high", None)
        self.s["summary_comparisons"] += high is not None
        if high is not None and high > f.last:
            return None
        self.s["completed_"+str(missing)] += 1
        self.s["completed_slots"] += len(self.p.b.slots)-col.rank
        return self._debts(col, self._unknown(f, missing))

    def _debts(self, col, ranks):
        debts, missing_owners = [], []
        for k in ranks:
            self.s["debt_groups"] += 1
            item = self.p.b.slots[k]
            missing_owners.append(item.owner)
            for slot in self.p.b.by_owner[item.owner]:
                self.s["debt_tests"] += 1
                if slot.rank >= col.rank:
                    debts.append(slot)
        self.s["debt_ordinals"] += len(debts)
        return missing_owners, sorted(debts, key=lambda t: t.rank)

    def _owed(self, item):
        return True

    def _discharge(self, row, f, debts):
        for item in debts:
            if f.done:
                break
            if self._owed(item):
                self._visit(row, item)

    def _settle(self, row, f, owners, debts):
        self._discharge(row, f, debts)
        if f.done:
            self.debit = 0
            for t in owners:
                self.s["final_tests"] += 1
                if t not in f.first:
                    payer = self.p.payer(row.owner, t)
                    if payer and payer[0] == row.rank:
                        self.debit += self.p.due(row.owner, t)
        return checked(self._full(row)-self.debit)

    def _full(self, row):
        a, b = self.p.a, self.p.b
        owner = row.owner
        initial = a.first[owner]
        promoted = 0
        if owner in a.extra:
            self.s["promotion_lookups"] += 1
            t = b.slots[b.literal[initial]].owner
            promoted = self.p.due(owner, t)
        if initial != row.literal:
            return promoted
        diagonal = self.p.diag.get(owner, {})
        self.s["completion_diagonal"] += len(diagonal)
        return checked(a.mass[owner]*self.mass-sum(diagonal.values())-promoted)

    def _visit(self, row, col):
        self.s["identity_probes"] += int(self.p.star)
        if self.p.star and row.literal == col.literal:
            self.s["identities"] += 1
            return False
        pays = self.p.payer(row.owner, col.owner) == (row.rank, col.rank)
        self.s["cells"] += int(pays)
        due = self.p.due(row.owner, col.owner) if pays else 0
        self.s["zero_due"] += int(not due)
        before = self.s["events"]
        if self.claim(row, col):
            self.total += due
        elif self.budget and due:
            self.s["negative_updates"] += 1
            self.debit = due if self.budget == 1 else self.debit+due
        changed = before != self.s["events"]
        self.s["reused"] += int(not changed)
        return changed

    def _begin(self, row, f):
        return self.p.a.first[row.owner] != row.literal

    def _complete_row(self, row):
        self.debit = 0
        start = self.total
        f = self.tapes[0][row.owner]
        changed = self._begin(row, f)
        for col in self.p.b.slots:
            if changed:
                if self._fold(row, col):
                    break
                debts = self._suffix(f, col)
                if debts is not None:
                    self.total = start+self._settle(row, f, *debts)
                    break
            changed = self._visit(row, col)

    def run(self):
        if not self.enabled:
            return super().run()
        for row in self.p.a.slots:
            self._complete_row(row)
        return self.finish()
