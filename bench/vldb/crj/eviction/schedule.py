"""Online scheduling receives only current verdicts and prefix resize handles."""
from dataclasses import dataclass

from .frontier import Frontier


@dataclass
class Stats:
    served: int = 0
    refused: bool = False
    events: int = 0
    backtracks: int = 0
    paired: int = 0
    repairs: int = 0
    resets: int = 0
    peak: int = 0
    clauses: int = 0


class _Prefixes:
    def __init__(self, resize, stats):
        self._resize = resize
        self._stats = stats
        self._live = {}, {}
        self._size = 0

    def lengths(self, s, t):
        return self._live[0].get(s, 0), self._live[1].get(t, 0)

    def _change(self, side, root, size):
        previous = self._live[side].get(root, 0)
        if size == previous:
            return
        self._resize(side, root, size)
        self._size += size - previous
        self._stats.peak = max(self._stats.peak, self._size)
        self._stats.events += max(0, size - previous)
        self._stats.backtracks += max(0, previous - size)
        if size:
            self._live[side][root] = size
        else:
            del self._live[side][root]

    def pair(self, left, right):
        self._change(0, *left)
        self._change(1, *right)

    def replace(self, target):
        # Complete both truncation passes before spending any new tokens.
        for side, keep in enumerate(target):
            for root, size in list(self._live[side].items()):
                if keep.get(root, 0) < size:
                    self._change(side, root, keep.get(root, 0))
        for side, keep in enumerate(target):
            for root, size in keep.items():
                self._change(side, root, size)


def limits(capacity, policy):
    """Phase rank cap and maximum event purchases in a finished phase."""
    if type(capacity) is not int or capacity < 1:
        raise ValueError("a positive integer event cap is required")
    if policy == "flush":
        if capacity < 2:
            raise ValueError("a paired round requires two event slots")
        return capacity // 2, 2 * (capacity // 2)
    if policy in ("alternate", "near"):
        p = capacity // 2
        return capacity, (capacity * (capacity + 3) - p * (p - 1)) // 2
    if policy not in ("cut", "hybrid"):
        raise ValueError("unknown eviction policy")
    pairs = 0 if policy == "cut" else capacity // 2
    return capacity, capacity * (capacity + 1) - pairs * pairs


def serve(rows, capacity, policy, test, resize):
    """Try all rows in order, without consulting previous output positions.

    test(s, t, x, y) returns True, False or None for undecided. The callback
    resize(side, root, n) sets one retained prefix to n. The output list
    belongs to the caller and is discarded on infeasibility.
    """
    limit, _ = limits(capacity, policy)
    pairs = 0 if policy == "cut" else capacity // 2
    stats = Stats()
    live = _Prefixes(resize, stats)
    frontier = Frontier(policy)
    first = 0
    answers = []
    for s, t in rows:
        while True:
            x, y = live.lengths(s, t)
            verdict = test(s, t, x, y)
            if verdict is not None:
                answers.append(verdict)
                stats.served += 1
                break
            left, right = (s, x + 1), (t, y + 1)
            if frontier.rank < pairs:
                frontier.pair(left, right)
                live.pair(left, right)
                stats.paired += 1
            elif policy != "flush":
                plan = frontier.insert(left, right)
                stats.repairs += 1
                if frontier.rank <= limit:
                    live.replace(plan)
            else:
                # The unmatched next edge proves rank limit + 1.
                frontier.pair(left, right)
            stats.clauses = max(stats.clauses, frontier.size)
            if frontier.rank > limit:
                if first == stats.served:
                    stats.refused = True
                    return None, stats
                live.replace(({}, {}))
                frontier = Frontier(policy)
                first = stats.served
                stats.resets += 1
    return answers, stats


def replay(rows, certificates, capacity, policy):
    """Synthetic trace adapter. Only the verdict of the current cell is exposed."""
    def test(s, t, x, y):
        return True if certificates[s, t].decided(x, y) else None

    return serve(rows, capacity, policy, test, lambda *_: None)[1]
