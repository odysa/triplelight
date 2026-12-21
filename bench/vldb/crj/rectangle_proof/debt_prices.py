"""Incremental diagonal prices from only retained matched-role observations."""


class Diagonals:
    """One disjoint key pair per rank. Keep its last observed unresolved cut."""
    def __init__(self, paid, replay, crossing):
        self.paid, self.replay = paid, replay
        self.crossing = crossing
        width = min(map(len, paid.axes))
        self.pending = []
        self.probes = self.lookups = self.updates = self.quoted = 0
        for i in range(width):
            a, b = [axis[i] for axis in paid.axes]
            self.probes += 1
            # Rank zero finished at the common cut. Each other matched
            # tape has seen one token, so the two maps have size at most one.
            if not i or a.done or b.done:
                self.pending.append(False)
                continue
            self.lookups += 3
            left, right = a.key in b.seen, b.key in a.seen
            shared = next(iter(a.seen)) in b.seen
            self.pending.append(not (left or right or shared))
        self.count = sum(self.pending)
        self.remaining = self.pending.copy() if replay else None
        self.shadow = self.quote = self.count
        self.last = [[1, 1] for _ in self.pending] if crossing else None
        self.residual = list(map(int, self.pending)) if crossing else None

    def _hit(self, owner, i, side, event):
        token, end = event
        self.probes += 1
        opposite = owner.axes[1-side][i]
        if end or token == opposite.key:
            return True
        if token is None:
            return False
        self.lookups += 1
        return token in opposite.seen

    def update(self, owner, i, side, event):
        if i >= len(self.pending):
            return
        self.updates += 1
        if owner is self.paid and self.pending[i]:
            if self._hit(owner, i, side, event):
                self.pending[i] = False
                self.count -= 1
            elif self.crossing:
                self.last[i][side] += 1
        if self.replay is None or not self.remaining[i]:
            return
        if owner is self.replay and self._hit(owner, i, side, event):
            self.remaining[i] = False
            self.shadow -= 1
            amount = 0
        if not self.crossing:
            return
        if self.remaining[i]:
            # Every completion must leave the last observed unresolved
            # rectangle on at least one axis. A still unresolved replay
            # also needs one token even if it already left that rectangle.
            self.quoted += 1
            a, b = self.last[i]
            f, r = self.replay.axes
            amount = max(1, 1 + min(a - f[i].depth, b - r[i].depth))
        self.quote += amount - self.residual[i]
        self.residual[i] = amount
