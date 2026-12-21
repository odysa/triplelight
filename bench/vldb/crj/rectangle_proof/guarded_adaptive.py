"""Pay for support recovery with observed reused calls, then cap each interval."""
from .guarded_bridge import Bridge
from .guarded_scan import Control
from .guarded_support import Support


class Adaptive(Bridge):
    """The no-direct sketch, primed only on funded row boundaries."""
    def __init__(self, *args, budget=2, rate=1, audit=None, distinct=False, **kwargs):
        if budget not in (1, 2) or not isinstance(rate, int) or rate < 1:
            raise ValueError("bad budget or positive integral price")
        Control.__init__(self, *args, **kwargs)
        self.audit, self.rate, self.budget = audit, rate, budget
        self.meter = "positive_entries" if distinct else "events"
        self.direct, self.refresh = False, True
        self.support, self.initial = None, True
        self.span = len(self.p.a.slots)+len(self.p.b.slots)+self.s["collision_tests"]
        self.enabled = self.active and self.combined and self.meeting and len(self.p.b.mass) > budget

    def _consider(self, row):
        self.s["activation_gates"] += 1
        scale = self.span+self.s[self.meter]
        if self.s["reused"] <= self.rate*scale:
            return
        if (len(self.p.a.slots)-row.rank)*len(self.p.b.slots) <= scale:
            self.s["small_suffix"] += 1
            self.enabled = False
            return
        if self.initial:
            self._prepare(1 if self.budget == 1 else 0)
            self.s["summary_words"] = 0
            self.initial = False
            if not self.enabled:
                return
        self.s["activations"] += 1
        self.s["purchased_scale"] += scale
        self.cut = 2*scale-self.span
        self.support = Support("sketch", self.tapes[1], self.p.b.by_owner,
                               self.xor, budget=self.budget)
        self.support.prime()

    def _release(self):
        index = self.support
        if self.audit:
            self.audit(index)
        self.s.update(index.s)
        high = (2+self.budget)*index.s["owner_records"]+4*index.s["weak_peak"]
        self.s["peak_fields_bound"] = max(self.s["peak_fields_bound"], high)
        self.support = None

    def updated(self, side, tape, vertex, owner, fresh):
        if self.meter == "positive_entries" and not fresh:
            return
        if self.support is None:
            self.s["idle_ticks"] += 1
            return
        self.s["active_ticks"] += 1
        if self.s[self.meter] >= self.cut:
            self.s["suspensions"] += 1
            self.s["after_reverse" if side else "after_forward"] += 1
            self._release()
            return
        super().updated(side, tape, vertex, owner, fresh)

    def run(self):
        if not self.active:
            return self.finish()
        for row in self.p.a.slots:
            if self.enabled and self.support is None:
                self._consider(row)
            if self.support:
                self._complete_row(row)
            else:
                self._ordinary_row(row)
        if self.support:
            self._release()
        return self.finish()
