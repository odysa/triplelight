"""Buy the active-half service only after the baseline has shown enough reuse."""
from .guarded_rebase import Rebase, _Book
from .guarded_retired import _empty
from .guarded_scan import Control


class _Cohort(_Book):
    """Rejoin the original halving schedule, even on a late activation."""
    def __init__(self, tapes, factor, stats, encoding):
        self._roster(factor, stats)
        self.tapes, self.encoding = tapes, encoding
        self.width = len(tapes)
        self.milestone = self.width//2
        for tape in tapes.values():
            self.s["restart_tests"] += 1
            if _empty(tape):
                self._close(tape)
                self.width -= 1
        while self.milestone and self.milestone >= self.width:
            self.milestone //= 2
        self._reset()

    def retire(self, tape):
        self._close(tape)
        self.width -= 1
        if self.epoch is None:
            return
        if self.width <= self.milestone:
            self.s["epoch_exits"] += 1
            self.milestone //= 2
            self._reset()
        else:
            self.epoch.retire(tape)


class Acquired(Rebase):
    """Meter fresh insertions only. The active row survives a mid-round cutoff."""
    def __init__(self, *args, rate=1, slack=1, all_reuse=False, **kwargs):
        if not all(isinstance(v, int) and v > 0 for v in (rate, slack)):
            raise ValueError("prices must be positive integers")
        Control.__init__(self, *args, **kwargs)
        self.budget, self.slack, self.rate = 0, slack, rate
        self.span = len(self.p.a.slots)+len(self.p.b.slots)+self.s["collision_tests"]
        self.enabled = (self.active and self.combined and self.meeting
                        and len(self.p.b.mass) >= 2)
        self.all_reuse = all_reuse
        self.eligible = self.enabled
        self.initial, self.support = True, None

    def _acquire(self, row):
        self.s["activation_gates"] += 1
        scale = self.span+self.s["positive_entries"]
        meter = self.s["reused" if self.all_reuse else "exposed"]
        if meter <= self.rate*scale:
            return
        remaining = (len(self.p.a.slots)-row.rank)*len(self.p.b.slots)
        if self.s["exposed"]+remaining <= (self.rate+1)*scale:
            self.s["small_suffix"] += 1
            self.enabled = False
            return
        if self.initial:
            self._prepare(0)
            self.s["summary_words"] = 0
            self.initial = False
            if not self.enabled:
                self.eligible = False
                return
        self.s["activations"] += 1
        self.s["purchased_scale"] += scale
        self.scale, self.cut = scale, 2*scale-self.span
        self.frozen = False
        self.support = _Cohort(self.tapes[1], self.p.b, self.s, "auto")

    def updated(self, side, tape, vertex, owner, fresh):
        if self.support is None:
            return
        if self.frozen:
            # A pinned mask still needs the row's exact retired mass.
            if side and vertex is None and tape.done:
                self.s["suspended_tests"] += 1
                if _empty(tape):
                    self.support.retire(tape)
            return
        if fresh:
            self.s["active_ticks"] += 1
            if self.s["positive_entries"] >= self.cut:
                self.frozen, self.held = True, None
                self.prior = self.s["reused"]
                self.s["suspensions"] += 1
                self.s["completed_scale"] += self.scale
                self.s["after_reverse" if side else "after_forward"] += 1
                self.s["during_settlement"] += int(self.stop)
                self.support.epoch = None
                return
        super().updated(side, tape, vertex, owner, fresh)

    def run(self):
        if not self.active:
            return self.finish()
        for row in self.p.a.slots:
            if self.enabled and not self.support:
                self._acquire(row)
            if self.support:
                self._complete_row(row)
                if self.frozen:
                    extra = self.s["reused"]-self.prior
                    self.s["exposed"] += extra
                    self.s["tail_exposure"] += extra
                    self.support = None
            else:
                prior = self.s["reused"]
                self._ordinary_row(row)
                if self.eligible:
                    self.s["exposed"] += self.s["reused"]-prior
        self.support = None
        return self.finish()
