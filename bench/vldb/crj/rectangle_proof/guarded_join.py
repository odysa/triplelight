"""Selected literal order with a shared class cursor and sparse payer ledger."""
from types import SimpleNamespace

from .guarded_eligibility import Thresholds
from .guarded_graph import MAX
from .guarded_mass import Ledger, Updates
from .guarded_scan import Search
from .witness_index import Roster


class Indexed(Search):
    def __init__(self, *args, eager=False, thresholds=True, notify=False, memo=False,
                 verify=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.eager, self.verify = eager, verify
        self.ledger = Ledger(self.p)
        self.slots = Roster(len(self.p.b.slots), 0, self.s, mode="memo" if memo else "lean",
                            direct="none", picker=None)
        axis = SimpleNamespace(index=self.p.b.literal,
                               tapes=[self.tapes[1][t.owner] for t in self.p.b.slots])
        self.slots.attach(axis, SimpleNamespace(index=self.p.a.literal))
        self.gates = Thresholds(self.p, self.slots, notify=notify) if thresholds else None

    def updated(self, side, tape, vertex, owner, fresh):
        if self.gates:
            self.gates.step(side, tape, vertex, owner)
        if fresh:
            if side:
                self.updates.reverse(self.col, vertex, self.f)
            else:
                self.updates.forward(vertex)

    def _claim(self, col):
        row = self.row
        f, r = self.f, self.tapes[1][col.owner]
        if self.gates is None:
            self.s["direct_extra_tests"] += 1
            if f.has(col, self.s) or r.has(row, self.s):
                self.s["direct_lazy"] += 1
                return
        if self.meeting and self.updates.covered(col, f):
            return
        if self.verify:
            # Independent, unpriced diagnostics. Never used to select or credit work.
            if (r.done or f.done or self.p.star and row.literal == col.literal
                    or f.has(col, self.audit) or r.has(row, self.audit)
                    or self.meeting and not f.seen.keys().isdisjoint(r.seen)):
                raise ArithmeticError(("unpaid call", row, col))
        self.col = col
        prior = self.s["events"]
        paid = self.claim(row, col, prechecked=True)
        if self.s["events"] < prior+2:
            raise ArithmeticError("claim without round")
        if self.p.payer(row.owner, col.owner) == (row.rank, col.rank):
            self.s["cells"] += 1
        else:
            self.s["zero_due"] += 1
        if r.done:
            self.ledger.release(row, col, paid, r, f.done)
            for sibling in self.p.b.by_owner[col.owner]:
                self.s["retire_slots"] += 1
                self.slots._detach(sibling.rank, "retire_park")
                self.slots.change(sibling.rank, 0, None)
        elif not paid and not f.done:
            raise ArithmeticError("negative uncovered live pair")
        elif self.gates and not f.done:
            self.gates.after(col, r)

    def _strip(self, row):
        self.row, self.f = row, self.tapes[0][row.owner]
        if not self.f.done:
            self.ledger.start(row)
            self.updates = Updates(self.slots, self.p, self.eager)
            if self.gates:
                self.gates.start(row)
            # Zero-length identity is on the selected literal, never its owner.
            self.slots.open(SimpleNamespace(key=row.literal, seen=self.f.seen), self.p.star)
            self.slots.start()
            while not self.f.done:
                j = self.slots.take(0)
                if j == self.slots.n:
                    break
                self._claim(self.p.b.slots[j])
            self.updates.commit()
            self.slots.close()
        self.ledger.finish(row, self.f)

    def run(self):
        if not self.active:
            return self.finish()
        if max(self.p.a.mass.values()) * self.ledger.mass > MAX:
            raise OverflowError("provisional row outside comparison")
        if self.verify:
            from collections import Counter
            self.audit = Counter()
        for j in range(self.slots.n):
            self.slots.change(j, None, 0)
        for row in self.p.a.slots:
            self._strip(row)
        if self.gates:
            self.gates.finish()
        self.total = self.ledger.total
        s = self.s
        if (s["events"] < 2*s["calls"] or s["temp_memberships"] > s["growth_writes"]
                or s["growth_reads"] > 2*s["growth_writes"] or s["temp_lazy"] > s["calls"]
                or s["ready"] > 2*s["first_insertions"]
                or s["notice_candidates"] > 2*s["first_insertions"]
                or s["temp_appends"] != s["temp_reads"]+s["temp_stale"]
                or s["replacement_scans"]+s["closure_scans"] > 2*s["first_insertions"]
                or s["direct_lazy"] > 4*s["first_insertions"]
                or s["diagonal_scans"] > 2*s["diagonal_terms"]):
            raise ArithmeticError(("unpriced guarded update", s))
        return self.finish()
