"""Maintain one uncovered representative per column in monotone local evidence."""
from collections import defaultdict


class Missing:
    """Groups in decreasing order of last use. Each group stores latest row first."""

    def __init__(self, n, labels, *, rows=None, columns=None):
        self._labels = tuple(labels)
        self._rows, self._columns = rows, columns
        if rows is not None and (len(rows) != len(self._labels) or len(set(rows)) != len(rows)
                                 or len(columns) != n):
            raise ValueError("need distinct opened rows and an aligned column roster")
        groups = defaultdict(list)
        for i in reversed(range(len(self._labels))):
            groups[self._labels[i]].append(i)
        self._groups = list(groups.values())
        self._waiting = [set() for _ in self._labels]
        self._cursor = [(0, 0)] * n
        self._witness = [None] * n
        self.known = [set() for _ in range(n)]
        self.row, self.live = -1, n
        self.moves = self.probes = self.deadlines = 0
        for j in range(n):
            self._seek(j)

    def active(self, j):
        return self._witness[j] is not None

    def _release(self, j):
        if self.active(j):
            self._waiting[self._witness[j]].remove(j)
            self._witness[j] = None

    def _seek(self, j):
        """Leave the column at any still-missing row, or prove it passive."""
        self._release(j)
        self.moves += 1
        group, member = self._cursor[j]
        facts = self.known[j]
        while group < len(self._groups):
            self.probes += 1
            ids = self._groups[group]
            if ids[0] < self.row:
                break
            label = self._labels[ids[0]]
            local = label in facts or self._rows is not None and self._columns[j] == label
            if local or member == len(ids) or ids[member] < self.row:
                group, member = group + 1, 0
                continue
            row = ids[member]
            if self._rows is not None and self._rows[row] in facts:
                member += 1
                continue
            self._cursor[j] = group, member
            self._witness[j] = row
            self._waiting[row].add(j)
            return False
        self.live -= 1
        return True

    def remove(self, j):
        if self.active(j):
            self._release(j)
            self.live -= 1

    def step(self, label):
        """Advance exactly one opened row. Recheck its expired predecessors only."""
        self.row += 1
        if self._labels[self.row] != label:
            raise ValueError("incorrect first-label order")
        if not self.row:
            return ()
        previous = list(self._waiting[self.row - 1])
        self.deadlines += len(previous)
        return [j for j in previous if self._seek(j)]

    def hit(self, j, label):
        """Add a distinct reverse arrival. Report a permanent local proof."""
        self.known[j].add(label)
        row = self._witness[j]
        if row is None:
            return False
        if self._labels[row] == label or self._rows is not None and self._rows[row] == label:
            return self._seek(j)
        return False

    def validate(self):
        """Price every state transition against a distinct fact or position."""
        facts = sum(map(len, self.known))
        n = len(self.known)
        if (self.deadlines > n + facts or self.moves > 2 * n + 2 * facts
                or self.probes > 3 * n + 5 * facts):
            raise ArithmeticError("unpriced witness movement")
        if sum(map(len, self._waiting)) != self.live:
            raise ArithmeticError("lost active representatives")
