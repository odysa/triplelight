"""Slow event ledger for tiny integer width-limited posting schedules.

Recompute balances from immutable service segments. No mutable reserve,
active-parent forest, per-copy flags or kernel arithmetic are imported.
"""
from collections import Counter, defaultdict

Q = 65_536


def up(amount, width):
    """Smallest integer y with width * y² >= amount²."""
    lo, hi = -1, amount
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if width * mid * mid < amount * amount:
            lo = mid
        else:
            hi = mid
    return hi


class Ledger:
    def __init__(self, width):
        assert width >= 2
        self.width = width
        self.activate_at = up(width * Q, width)
        self.segments = defaultdict(list)
        self.activation = {}
        self.saturated = set()
        self.steps = 0

    def service(self, key, root):
        return sum(dt for cursor, dt, _ in self.segments[key] if cursor == root)

    def total(self, key):
        return sum(dt for _, dt, _ in self.segments[key])

    def cap(self, key):
        # The first activation incident to a shared interval owns it.
        when = self.activation[key]
        claim = sum(dt for _, dt, other in self.segments[key] if other is not None
                    and (other not in self.activation or when < self.activation[other]))
        assert 0 <= claim <= Q
        return Q + up((self.width - 1) * Q + claim, self.width) - claim

    def due(self, key, root):
        paid = self.total(key)
        if paid < Q:
            return Q - paid
        # Partition the first Q units among copies in chronological order.
        shares = Counter()
        for cursor, dt, _ in self.segments[key]:
            shares[cursor] += dt
            if sum(shares.values()) == Q:
                break
        assert sum(shares.values()) == Q
        mass = Q - shares[root]
        if max(shares.values()) > Q - 7:
            mass = 0 if shares[root] > Q - 7 else Q
        personal = up(mass, self.width) + shares[root] - self.service(key, root)
        common = (self.cap(key) if key in self.activation else self.activate_at) - paid
        delay = min(personal, common)
        assert delay >= 0
        return delay

    def offer(self, keys, roots):
        """Both heads stay selected until one or both are deliverable."""
        start = self.steps
        duration = 0
        while True:
            self.steps += 1
            dt = min(self.due(k, r) for k, r in zip(keys, roots))
            shared = all(self.total(k) < Q for k in keys)
            if dt:
                duration += dt
                for side, (key, root) in enumerate(zip(keys, roots)):
                    other = keys[1 - side] if shared else None
                    self.segments[key].append((root, dt, other))
                for side, key in enumerate(keys):
                    if self.total(key) == self.activate_at:
                        self.activation.setdefault(key, (self.steps, side))
                for key in keys:
                    if key in self.activation and self.total(key) == self.cap(key):
                        self.saturated.add(key)
            winners = [side for side in (0, 1) if self.due(keys[side], roots[side]) == 0]
            if winners:
                assert duration <= Q and self.steps - start <= 5
                return duration, winners
            assert dt > 0
