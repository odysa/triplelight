"""Exact price of a dynamic owner over growing retained labels, with metered access."""
from dataclasses import dataclass


@dataclass
class _Charge:
    original: int
    eligible: int
    touched: bool = False
    billed: int = 0


class Clock:
    """Price only ranks that expose at least one non-head label this strip."""
    def __init__(self, n, stats):
        self.stats = stats
        self.epoch = 0
        self.last = {}
        self.until = [0]*n
        self.tied = [0]*n
        stats["oracle_slots"] += 2*n
        self.visits = {}

    def begin(self):
        self.epoch += 1

    def mark(self, vertex):
        self.last[vertex] = self.epoch
        self.stats["oracle_marks"] += 1

    def scan(self, rank, head, position):
        s = self.stats
        s["oracle_lookups"] += 1
        item = self.visits.get(rank)
        if item is None:
            s["oracle_stamps"] += 1
            s["oracle_reads"] += 2
            last = self.last.get(head, 0)
            eligible = self.until[rank] if last <= self.tied[rank] else 0
            item = self.visits[rank] = _Charge(head, eligible)
            s["oracle_openings"] += 1
        item.billed += 1
        item.touched |= position <= item.eligible
        s["oracle_probes"] += 1

    def finish(self, sizes):
        s = self.stats
        s["oracle_peak"] = max(s["oracle_peak"], len(self.visits))
        for rank, item in self.visits.items():
            s["oracle_stamps"] += 1
            head_hit = self.last.get(item.original, 0) == self.epoch
            saving = int(not head_hit and item.touched)
            cost = item.billed-saving
            self.until[rank] = sizes[rank] if cost else 0
            self.tied[rank] = self.epoch
            s["oracle_reads"] += int(cost > 0)
            s["oracle_writes"] += 2
            s["oracle_settled"] += 1
            s["extra_hits"] += item.billed-int(not head_hit)
            s["initial_misses"] += int(not head_hit)
            s["dynamic_opt"] += cost
            s["dynamic_savings"] += saving
            if cost:
                yield rank
        self.visits.clear()
