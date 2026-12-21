"""Disjoint payment, prepayment and replacement over representative classes."""
from .guarded_graph import checked


class Ledger:
    def __init__(self, product):
        self.p, self.s = product, product.stats
        self.closed = {}
        self.total = product.identity
        self.mass = sum(product.b.mass.values())
        self.s["mass_initial"] = len(product.b.mass)

    def start(self, row):
        owner = row.owner
        initial = self.p.a.first[owner] == row.literal
        self.value = self.p.a.mass[owner]*self.mass if initial else 0
        self.s["provisional"] += int(initial)
        for t, amount in self.p.diag.get(owner, {}).items():
            self.s["diagonal_scans"] += 1
            self.s["closure_lookups"] += 1
            if t in self.closed:
                continue
            if initial:
                self.value -= amount
            payer = self.p.payer(owner, t)
            if payer and initial != (payer[0] == row.rank):
                due = self.p.due(owner, t)
                self.value += -due if initial else due
                self.s["diagonal_transfers"] += 1

    def release(self, row, col, answer, reverse, replace):
        """The entire target class closes even at a nonpaying alias."""
        t = col.owner
        self.closed[t] = row.rank
        self.mass -= self.p.b.mass[t]
        self.s["closures"] += 1
        if not answer and not replace:
            payer = self.p.payer(row.owner, t)
            if payer and payer[0] == row.rank:
                self.value -= self.p.due(row.owner, t)
                self.s["negatives"] += 1
        for source in reverse.first:
            self.s["closure_scans"] += 1
            # The narrow direct table already cached successful demand membership.
            payer = self.p.payer(source, t)
            if payer and payer[0] > row.rank:
                self.total += self.p.due(source, t)
                self.s["prepayments"] += 1

    def finish(self, row, forward):
        if forward.done:
            self.s["replacements"] += 1
            self.value = 0
            for target in forward.first:
                self.s["replacement_scans"] += 1
                self.s["closure_lookups"] += 1
                if self.closed.get(target, row.rank) < row.rank:
                    continue
                payer = self.p.payer(row.owner, target)
                if payer and payer[0] == row.rank:
                    self.value += self.p.due(row.owner, target)
                    self.s["replacement_hits"] += 1
        self.total += checked(self.value)


class Updates:
    """Pay for temporary growth only through its one possible sibling."""
    def __init__(self, slots, product, eager):
        self.s, self.slots = product.stats, slots
        self.cols, self.eager = product.b.by_owner, eager
        self.later = {}
        self.staged = {}
        self.pending = 0

    def forward(self, v):
        self.slots.expose(v)
        if self.eager:
            self.s["temp_lookups"] += 1
            for j in self.later.pop(v, ()):
                self.s["temp_reads"] += 1
                self.slots._detach(j, "temp_cancel")
                self.pending -= 1

    def reverse(self, col, v, fresh):
        self.s["growth_writes"] += 1
        self.staged.setdefault(col.owner, []).append(v)
        if not self.eager:
            return
        self.s["sibling_tests"] += 1
        sibling = self.cols[col.owner][-1].rank
        if sibling > col.rank and self.slots.placed[sibling]:
            self.s["temp_memberships"] += 1
            if v in fresh.seen:
                self.slots._detach(sibling, "temp_now")
            else:
                self.later.setdefault(v, []).append(sibling)
                self.pending += 1
                self.s["temp_appends"] += 1
                self.s["temp_peak"] = max(self.s["temp_peak"], self.pending)

    def covered(self, col, fresh):
        if not self.eager:
            self.s["slice_lookups"] += 1
            for v in self.staged.get(col.owner, ()):
                self.s["temp_memberships"] += 1
                if v in fresh.seen:
                    self.s["temp_lazy"] += 1
                    return True
        return False

    def commit(self):
        self.s["temp_stale"] += self.pending
        for owner, values in self.staged.items():
            self.s["growth_groups"] += 1
            for col in self.cols[owner]:
                self.s["growth_ranks"] += 1
                j = col.rank
                if not self.slots.live[j]:
                    continue
                if self.slots.head[j] is None:
                    # An unvisited sibling may still be placed in the sentinel group.
                    self.slots._detach(j, "activated_late")
                for v in values:
                    self.s["growth_reads"] += 1
                    self.s["pending_writes"] += 1
                    self.slots.pending.append((j, v))
