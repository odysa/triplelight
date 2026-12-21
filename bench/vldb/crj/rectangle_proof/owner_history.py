"""Reconstruct monotone meeting owners from first proposals and final reverse tapes."""
from dataclasses import dataclass


@dataclass
class Ownership:
    # One-based ranks. Each survivor owns at most one promoted rank.
    ranks: dict
    owners: dict


@dataclass
class Recovery:
    state: Ownership
    validation_reads: int
    assignment_reads: int
    retired_candidates: int


class History:
    """Retain one proposal per column, without maintaining any reverse index."""

    def __init__(self, *, paid_only):
        self._paid_only = paid_only
        self._proposals = {}
        self.reads = 0

    def __len__(self):
        return len(self._proposals)

    def offer(self, t, v, count):
        # count = number of distinct reverse (column, vertex) arrivals
        # through this pivot. Actual ordinals in the tables start at 0.
        self._proposals.setdefault(t, (v, count))

    def visit(self, s, t, seen, paid, yes):
        if not yes or t in self._proposals or self._paid_only and not paid:
            return
        row, column = seen.left[s], seen.right[t]
        if s in column or t in row or next(iter(column)) in row or next(iter(row)) in column:
            return
        self.reads += len(column)
        self.offer(t, min(v for v in column if v in row), seen.watermark())

    def recover(self, reverse, live):
        """Rebuild all ranks, including those proposed by retired columns."""
        clocks = {}
        ranks = {}
        reads = assignments = retired = 0
        active = set(live)
        previous = 0
        for t, (v, count) in self._proposals.items():
            if count < previous or reverse[t][v] >= count:
                raise ValueError("invalid proposal watermark")
            previous = count
            retired += t not in active
            # A prior promotion already assigned this column iff its
            # witness was visible here by the candidate's watermark.
            for h, ordinal in reverse[t].items():
                reads += 1
                if ordinal < count and h in ranks:
                    break
            else:
                ranks[v] = len(ranks) + 1
                clocks[v] = count
        owners = {}
        for t in active:
            first = None
            for v, ordinal in reverse[t].items():
                assignments += 1
                if v in ranks:
                    event = max(ordinal + 1, clocks[v]), ranks[v]
                    if first is None or event < first:
                        first = event
            if first is not None:
                owners[t] = first[1]
        return Recovery(Ownership(ranks, owners), reads, assignments, retired)
