"""Exact capacitated placement along a chain of overlapping donor pairs."""

from collections import defaultdict, deque
from itertools import accumulate


class Chain:
    """A batch gains a saved call and one shared donor per internal junction."""

    def __init__(self, case, ranks):
        self.ranks = ranks
        self.cap = case.limits
        left = [case.lengths[case.offers[i][0]] for i in ranks]
        right = case.lengths[case.offers[ranks[-1]][-1]]
        self.bytes = list(accumulate(left + [right], initial=0))
        self.savings = list(accumulate((self.cap.call + size for size in left), initial=0))
        self.margin = list(accumulate((case.margin[i] for i in ranks), initial=0))

    def fits(self, a, b, reuse):
        size = self.bytes[b + 1] - self.bytes[a + int(reuse)]
        return b - a <= self.cap.group and size <= self.cap.bytes

    def carry(self, a):
        return self.bytes[a + 1] - self.bytes[a]

    def batches(self, b, weight, reuse):
        """Feasible last batches and their margins for a prefix ending before b."""
        for a in range(b - 1, -1, -1):
            if not self.fits(a, b, reuse and a > 0):
                break
            gain = self.margin[b] - self.margin[a] + weight * (self.savings[b] - self.savings[a + 1])
            if self.fits(a, b, False):
                yield a, False, gain
            if reuse and a:
                yield a, True, gain + weight * self.carry(a)

    def common(self, weight, reuse):
        """For common scans and arbitrary singleton loads, choose batches with a two-state DP."""
        # A certificate on the incoming edge requires selection of the prior rank.
        best, ending = [(0, 0)], [None]
        traceback = []
        for b in range(1, len(self.ranks) + 1):
            score = source = None
            for a, carry, gain in self.batches(b, weight, reuse):
                prior, count = ending[a] if carry else best[a]
                option = prior + gain, count - (b - a)
                if score is None or option > score:
                    score, source = option, (a, carry)
            ending.append(score)
            traceback.append(source)
            best.append(max(best[-1], score))
        solution = []
        b, forced = len(self.ranks), False
        while b:
            if forced or best[b] > best[b - 1]:
                a, forced = traceback[b - 1]
                solution.extend(self.ranks[a:b])
                b = a
            else:
                b -= 1
        return solution, best[-1][0]

    def column(self, b, reuse):
        """H(a,b) for all starts. Reprice a fresh first batch and an optional carried suffix."""
        fresh = [0] * (len(self.ranks) + 1)
        suffix = 0
        queues = [deque() for _ in range(1 + reuse)]
        for a in range(b - 1, -1, -1):
            # A smaller endpoint with at least the same value dominates for every earlier start.
            value = self.savings[a + 1] + suffix
            for carry, queue in enumerate(queues):
                while queue and queue[-1][1] <= value:
                    queue.pop()
                queue.append((a + 1, value))
                while not self.fits(a, queue[0][0], carry):
                    queue.popleft()
            fresh[a] = queues[0][0][1] - self.savings[a + 1]
            suffix = queues[-1][0][1] - self.savings[a + 1] + (self.carry(a) if reuse else 0)
        return fresh

    def weighted_columns(self, spans, reuse):
        """Mixed interval differences factor into a batch discount difference and coverage load."""
        n = len(self.ranks)
        expired = defaultdict(list)
        starts = [0] * n
        for (u, v), weight in spans.items():
            starts[u] += weight
            expired[v].append((u, weight))
        previous = [0] * (n + 1)
        aggregate = [0] * (n + 1)
        for b in range(1, n + 1):
            for u, weight in expired[b - 1]:
                starts[u] -= weight
            mass = list(accumulate(starts))
            column = self.column(b, reuse)
            current = [0] * (n + 1)
            for a in range(b - 1, -1, -1):
                difference = column[a] - column[a + 1] - previous[a] + previous[a + 1]
                current[a] = current[a + 1] + aggregate[a] - aggregate[a + 1] + mass[a] * difference
            previous, aggregate = column, current
            yield current

    def overlapping(self, spans, reuse):
        """A selected run earns the clipped reward of every intersecting demand."""
        best = [(0, 0)]
        traceback = []
        for b, current in enumerate(self.weighted_columns(spans, reuse), 1):
            score, source = best[-1], None
            for a in range(b - 1, -1, -1):
                value, count = best[max(0, a - 1)]  # require a break before this maximal run
                option = value + self.margin[b] - self.margin[a] + current[a], count - (b - a)
                if option > score:
                    score, source = option, a
            best.append(score)
            traceback.append(source)
        solution = []
        b = len(self.ranks)
        while b > 0:
            a = traceback[b - 1]
            if a is None:
                b -= 1
            else:
                solution.extend(self.ranks[a:b])
                b = a - 1
        return solution, best[-1][0]
