"""Transfer grounded signs or exclude an entire sink using complete seed cuts."""
from itertools import product

from .sink import run
from .sink_price import Ledger

RULES = ("transfer", "descent", "both", "anchor", "reserve", "priced")
FIELDS = ("unions", "transfer_no", "transfer_yes", "descent_groups", "descent_no",
          "anchors", "full_rounds", "max_streak", "sink_roles")


def _covered(f, r, supported):
    # Recheck the actual premises against the popped set. The worker
    # instead records one conditional bit during graph construction.
    return ((f.complete and all(supported(q) for q in product(f.first, (r.root,))))
            or (r.complete and all(supported(q) for q in product((f.root,), r.first)))
            or (f.complete and r.complete and all(supported(q) for q in product(f.first, r.first))))


class _Cycles:
    def __init__(self, rule, audit):
        if rule not in RULES:
            raise ValueError("unknown transfer rule")
        self.rule, self.audit = rule, audit
        self.classes = {}
        self.unions = self.transfer_no = self.transfer_yes = 0
        self.descent_groups = self.descent_no = 0
        self.anchors = self.full_rounds = self.streak = self.max_streak = self.sink_roles = 0

    def close(self, sink, demands, index, answers, sources, targets):
        group = frozenset(sink)

        def supported(pair):
            i = index.get(pair)
            return pair[0] != pair[1] and i is not None and (answers[i] is False or i in group)

        if self.rule != "transfer" and all(_covered(sources[s], targets[t], supported)
                                          for s, t in (demands[i] for i in sink)):
            self.descent_groups += 1
            return True
        if self.rule != "descent":
            # Arcs between unresolved members are permanent. A later
            # component containing any member must contain its whole class.
            parts = {self.classes.get(i, frozenset((i,))) for i in sink}
            if any(not part <= group for part in parts):
                raise ArithmeticError("an unfinished sign class split")
            self.unions += len(parts)-1
            for i in sink:
                self.classes[i] = group
        return False

    def recipients(self, index, value):
        members = self.classes.get(index, (index,))
        if value:
            self.transfer_yes += len(members)-1
        else:
            self.transfer_no += len(members)-1
        return members

    def representative(self, sink, stats):
        return (len(sink) > 1 and (self.rule == "anchor"
                or (self.rule == "reserve" and self.streak < 3
                    and stats.events+2 <= stats.max_roots*self.full_rounds)))

    def record(self, anchor, roots, selected, stats):
        self.sink_roles += len(roots)
        if anchor:
            self.anchors += 1
            self.streak += 1
            self.max_streak = max(self.max_streak, self.streak)
        else:
            self.full_rounds += 1
            self.streak = 0
        if self.rule == "reserve" and stats.events > stats.max_roots*self.full_rounds:
            raise ArithmeticError("representative overspent prior full rounds")
        if self.audit is not None:
            self.audit(selected)


def simulate(graph, rows, plus, inverse, width, rule, *, audit=None, **options):
    cycles = _Cycles(rule, audit)
    ledger = Ledger(4, 1) if rule == "priced" else None
    c, answers = run(graph, rows, plus, inverse, width, cycle=cycles,
                     finance=ledger.fund if ledger else None, **options)
    if cycles.unions != cycles.transfer_no+cycles.transfer_yes:
        raise ArithmeticError("lost a sign class")
    counts = vars(c) | {k: getattr(cycles, k) for k in FIELDS}
    if ledger:
        counts.update(ledger.finish(c))
    return counts, answers
