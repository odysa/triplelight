"""Cost bounds from bounded deterministic prefixes, with no graph argument."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Price:
    paired: int
    solo: int

    @property
    def low(self):
        return self.paired + int(bool(self.solo))

    @property
    def high(self):
        return self.paired + self.solo


def settle(menu, frontier, proved, *, start=None):
    """Run the capped clock. Keys are (side, root). Input pairs retain order.

    proved must be a deterministic increasing predicate of the two local
    prefix lengths. A round advances both roles that still have credit.
    """
    position = dict.fromkeys(frontier, 0)
    if start is not None:
        for key, value in start.items():
            if not 0 <= value <= frontier[key]:
                raise ValueError("invalid initial prefix")
            position[key] = value
    both = one = 0
    for s, t in menu:
        left, right = (0, s), (1, t)
        i, j = position[left], position[right]
        while not proved(s, t, i, j):
            f, r = i < frontier[left], j < frontier[right]
            if not (f or r):
                raise ValueError("insufficient prefixes to settle a ticket")
            if f and r:
                both += 1
            else:
                one += 1
            i, j = i + f, j + r
        position[left], position[right] = i, j
    return Price(both, one), position


def verdict(s, t, a, b, mixed):
    """Each state is a bit set of positive arrivals and an exhaustion flag."""
    x, done = a
    y, over = b
    if x >> t & 1 or y >> s & 1 or (mixed and x & y):
        return True
    return False if done or over else None


def quote(menu, retained, mixed):
    """A complete price interval. No access to any unpaid event."""
    limits = {k: len(tape) - 1 for k, tape in retained.items()}

    def proved(s, t, i, j):
        return verdict(s, t, retained[0, s][i], retained[1, t][j], mixed) is not None

    price, _ = settle(menu, limits, proved)
    return price


def price_only(menu, retained, mixed, price, fetch):
    """Get the exact number of rounds using at most max(solo - 1, 0) fresh reads.

    Pass the very same sequence and graph version as for quote. The fetch
    callback returns one next event state. This method does not return a
    traversal transcript or produce query results.
    """
    if price.low == price.high:
        return price.low, 0
    position = dict.fromkeys(retained, 0)
    latest = {}
    rounds = extra = 0

    def state(key):
        i = position[key]
        return retained[key][i] if i < len(retained[key]) else latest[key]

    for s, t in menu:
        keys = (0, s), (1, t)
        while verdict(s, t, state(keys[0]), state(keys[1]), mixed) is None:
            for key in keys:
                position[key] += 1
                if position[key] >= len(retained[key]):
                    if extra == price.solo - 1:
                        return price.high, extra
                    latest[key] = fetch(key, position[key])
                    extra += 1
            rounds += 1
    return rounds, extra
