"""One exact threshold per demanded representative of a newly reached class."""
from collections import Counter, defaultdict

from .witness_heap import Heap


class Thresholds:
    def __init__(self, product, slots, *, notify):
        self.p, self.s, self.slots = product, product.stats, slots
        self.forward = defaultdict(list)
        self.reverse = defaultdict(list)
        self.price = Counter()
        self.clocks = {}
        self.pending = 0
        self.literal = product.graph.mode in ("Raw", "Group")
        self.notify = notify

    def start(self, row):
        self.row = row
        self.s["direct_starts"] += 1
        for j in self.forward.get(row.owner, ()):
            self.s["forward_replays"] += 1
            self.slots._detach(j, "forward_suppressed")
        for record in self.reverse.pop(row.rank, ()):
            self.s["reverse_replays"] += 1
            if self.notify:
                self.s["notice_tests"] += 1
                if record.has(row, self.s):
                    self.s["owner_lookups"] += 1
                    for item in self.p.b.by_owner[record.key]:
                        self.slots._detach(item.rank, "reverse_suppressed")
            else:
                self.slots._detach(record, "reverse_suppressed")

    def after(self, col, tape):
        if self.notify:
            self.s["notice_siblings"] += 1
            later = self.p.b.by_owner[col.owner][-1].rank
            if col.rank < later and self.slots.placed[later]:
                self.s["notice_tests"] += 1
                if tape.has(self.row, self.s):
                    self.slots._detach(later, "reverse_suppressed")

    def _activate(self, side, tape, slot):
        self.s["ready"] += 1
        if not side:
            self.slots._detach(slot.rank, "forward_suppressed")
            self.s["owner_lookups"] += 1
            if self.p.a.by_owner[tape.key][-1].rank > self.row.rank:
                self.s["forward_saved"] += 1
                self.forward[tape.key].append(slot.rank)
            return
        if slot.rank < self.row.rank:
            self.s["past_horizons"] += 1
            return
        self.s["owner_lookups"] += 1
        for col in self.p.b.by_owner[tape.key]:
            if slot.rank == self.row.rank:
                self.slots._detach(col.rank, "reverse_suppressed")
            else:
                self.s["reverse_saved"] += 1
                self.reverse[slot.rank].append(col.rank)

    def step(self, side, tape, v, new_owner):
        factor = self.p.axes[1-side]
        if self.notify and side:
            if new_owner is not None:
                self.s["owner_lookups"] += 1
                for item in factor.by_owner[new_owner]:
                    self.s["notice_candidates"] += 1
                    if item.rank > self.row.rank:
                        self.s["reverse_saved"] += 1
                        self.reverse[item.rank].append(tape)
            return
        if self.literal:
            if v is not None:
                self.s["literal_map_probes"] += 1
                i = factor.literal.get(v)
                self.s["horizon_probes"] += int(i is not None)
                if i is not None and tape.first[factor.slots[i].owner] == tape.generation:
                    self._activate(side, tape, factor.slots[i])
            return
        self.s["clock_lookups"] += 1
        pending = self.clocks.get(tape)
        while pending:
            k = pending.first()
            self.s["threshold_comparisons"] += int(v is not None)
            if v is not None and k > v:
                break
            pending.erase(k)
            self.pending -= 1
            self.s["literal_map_probes"] += 1
            self._activate(side, tape, factor.slots[factor.literal[k]])
        if new_owner is None:
            return
        self.s["owner_lookups"] += 1
        for slot in factor.by_owner[new_owner]:
            self.s["threshold_comparisons"] += 1
            if slot.literal <= v:
                self._activate(side, tape, slot)
            else:
                if pending is None:
                    pending = self.clocks[tape] = Heap(self.price, "threshold")
                    self.s["clocks"] += 1
                pending.insert(slot.literal)
                self.pending += 1
                self.s["clock_peak"] = max(self.s["clock_peak"], len(pending))
                self.s["pending_threshold_peak"] = max(self.s["pending_threshold_peak"], self.pending)

    def finish(self):
        for name, count in self.price.items():
            self.s["gate_"+name] = count
        self.s["thresholds_unfinished"] = self.pending
