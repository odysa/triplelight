"""Close sparse guarded rows via shared literal witnesses on retained tapes."""
from .guarded_graph import checked
from .guarded_holes import Completion
from .guarded_support import FROZEN, RULES, Support


class Bridge(Completion):
    """Sparse completion from literals or, optionally, direct evidence."""
    _visit = Completion._ordinary_cell
    frozen = False

    def __init__(self, *args, rule=None, direct=False, budget=1, refresh=False, **kwargs):
        if rule is None:
            rule = "first" if self.frozen else "sketch"
        if rule not in RULES or (rule in FROZEN) != self.frozen:
            raise ValueError("use the matching admission policy")
        if budget not in (1, 2):
            raise ValueError("bridge requires one or two gaps")
        super().__init__(*args, budget=budget if direct or budget == 1 else 0, **kwargs)
        self.budget = budget
        self.refresh = refresh
        self.support, self.direct = None, direct
        if self.enabled and not direct:
            self.s["summary_words"] = 0
        if self.enabled and self.meeting and len(self.p.b.mass) > budget:
            self.support = Support(rule, self.tapes[1], self.p.b.by_owner,
                                   self.xor, self.s, budget)
        elif not direct:
            self.enabled = False

    def _confirm(self, holes):
        if holes is None or self.gaps == ():
            return
        self.s["confirmations"] += 1
        if self.gaps is None:
            self.gaps = holes
        else:
            self.s["combine_bound"] += len(self.gaps)*len(holes)
            before = len(self.gaps)
            self.gaps = tuple(i for i in self.gaps if i in holes)
            self.s["combinations"] += int(len(self.gaps) != before)

    def _begin(self, row, f):
        self.gaps, self.front = None, f
        promoted = super()._begin(row, f)
        if promoted and self.support and self.support.exact:
            for v in f.seen:
                self.s["alias_rescans"] += 1
                self._confirm(self.support.holes(v))
                if self.gaps == ():
                    break
        return promoted

    def updated(self, side, tape, vertex, owner, fresh):
        if self.direct:
            super().updated(side, tape, vertex, owner, fresh)
        if not fresh or not self.support:
            return
        if side:
            self.support.insert(tape, vertex)
        else:
            self.s["forward_fresh"] += 1
        if self.gaps == ():
            return
        holes = self.support.holes(vertex)
        if side and holes is not None:
            self.s["bridge_memberships"] += 1
            if vertex not in self.front.seen:
                return
        self._confirm(holes)

    def _owed(self, item):
        if not self.refresh or self.gaps is None:
            return True
        self.s["refresh_tests"] += 1
        owner = self.p.b.by_owner[item.owner][0].rank
        if owner in self.gaps:
            return True
        self.s["refreshed"] += 1
        return False

    def _settle(self, row, f, owners, debts):
        # At exit every obligation has a verdict. Only a negative can
        # reduce the full row ceiling. Inspect the original holes once.
        self._discharge(row, f, debts)
        debit = 0
        for owner in owners:
            if f.done:
                self.s["final_tests"] += 1
                negative = owner not in f.first
            else:
                self.s["reverse_clocks"] += 1
                r = self.tapes[1][owner]
                self.s["final_tests"] += int(r.done)
                negative = r.done and row.owner not in r.first
            if negative:
                payer = self.p.payer(row.owner, owner)
                if payer and payer[0] == row.rank:
                    debit += self.p.due(row.owner, owner)
                    self.s["debit_payments"] += 1
        return checked(self._full(row)-debit)

    def _suffix(self, f, col):
        if self.support:
            self.s["bridge_checks"] += 1
            left = len(self.p.b.slots)-col.rank
            if self.gaps is not None:
                count = len(self.gaps)
                debts = self._debts(col, self.gaps)
                if left > len(debts[1]):
                    self.s["bridge_slots"] += left
                    self.s["bridge_"+str(count)] += 1
                    return debts
                self.s["bridge_declined"] += 1
        return super()._suffix(f, col) if self.direct else None


class Frozen(Bridge):
    """Control that locks labels in the ordinary successful meeting order."""
    frozen = True

    def _member(self, v, tape):
        found = super()._member(v, tape)
        if found and self.support and self.support.offer(v):
            self._confirm(self.support.holes(v))
        return found

    def _visit(self, row, col):
        # Even a cached meeting can change the set of nominated witnesses.
        before = self.gaps
        paid = self._ordinary_cell(row, col)
        return paid or before != self.gaps
