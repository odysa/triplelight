"""Read-count frontier of one immutable frame interval per source, with exact byte debits."""
from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass

from audit_pack import require


@dataclass(frozen=True)
class Hit:
    # Half-open frame intervals. Visibility bounds payload savings independently
    # from the demand used to evaluate an optimistic or guaranteed call count.
    demand: tuple
    visible: tuple
    cap: int


def plateaus(changes, first, last, count):
    """Inclusive ranges of endpoints with identical residual group counts."""
    for point in sorted(changes):
        if point > last:
            break
        if point > first:
            yield first, point-1, count
            first = point
        count += changes[point]
    if first <= last:
        yield first, last, count


def profile(axis, span, hits):
    """Left counts increase just inside a group. Right counts use reverse grouping."""
    near, far = Counter(), Counter()
    total = 0
    for hit in hits:
        lo, hi = hit.demand
        require(0 <= lo <= hi < len(axis), "invalid demand")
        start, end = lo, hi
        count = 0
        while start < hi:
            near[start+1] += 1
            stop = bisect_right(axis, axis[start]+hit.cap, start+1, hi+1)-1
            require(stop > start, "frame exceeds left cap")
            start, count = stop, count+1
        total += count
        while end > lo:
            far[end] -= 1
            prev = bisect_left(axis, axis[end]-hit.cap, lo, end)
            require(prev < end, "frame exceeds right cap")
            end, count = prev, count-1
        require(count == 0, "forward and reverse partitions disagree")
    a, b = span
    return (total, list(plateaus(near, a, b-1, 0)), list(plateaus(far, a+1, b, total)))


def combine(spans):
    union = []
    for first, last in sorted(spans):
        if last <= first:
            continue
        if union and first <= union[-1][1]:
            union[-1] = (union[-1][0], max(last, union[-1][1]))
        else:
            union.append((first, last))
    return union


def overlap(axis, span, visible):
    left, right = max(span[0], visible[0]), min(span[1], visible[1])
    return axis[right]-axis[left] if left < right else 0


class Domain:
    """All placements of a single contiguous resident clip inside a legal first fill."""

    def __init__(self, axis, first, stop):
        require(0 <= first <= stop < len(axis), "invalid storage domain")
        self.axis, self.span = axis, (first, stop)
        self._min = [[(axis[i+1]-axis[i], i) for i in range(first, stop)]]
        require(all(size > 0 for size, _ in self._min[0]), "nonpositive frame")
        step = 1
        while 2*step <= stop-first:
            layer = self._min[-1]
            self._min.append([min(a, b) for a, b in zip(layer, layer[step:])])
            step *= 2

    def narrowest(self, left, right, visible):
        """Minimize width inside two endpoint bands subject to one visible hit."""
        a, b = left
        c, d = right
        # Positive overlap with [i,j) requires start < j and stop > i.
        b = min(b, visible[1]-1)
        c = max(c, visible[0]+1)
        if a > b or c > d or a >= d:
            return None
        if b < c:
            return b, c
        # Overlapping endpoint bands permit one whole frame. The minimum
        # is a range minimum over legal starts, independent of frame sizes.
        lo = max(a, c-1)-self.span[0]
        hi = min(b, d-1)-self.span[0]
        k = (hi-lo+1).bit_length()-1
        layer = self._min[k]
        _, rank = min(layer[lo], layer[hi+1-(1 << k)])
        return rank, rank+1

    def options(self, hits, header, *, whole=False):
        """Minimum charge for each reduction, unrestricted or requiring byte savings."""
        if not hits or self.span[0] == self.span[1]:
            return []
        baseline, left, right = profile(self.axis, self.span, hits)
        eligible = combine(hit.visible for hit in hits)
        best = {}
        for a, b, prefix in left:
            for c, d, suffix in right:
                if whole and (a != self.span[0] or d != self.span[1]):
                    continue
                starts, ends = ((a, a), (d, d)) if whole else ((a, b), (c, d))
                gain = baseline - prefix - suffix
                for i, bound in enumerate([self.span, *eligible]):
                    span = self.narrowest(starts, ends, bound)
                    if not span:
                        continue
                    charge = header + self.axis[span[1]] - self.axis[span[0]]
                    saved = sum(overlap(self.axis, span, hit.visible) for hit in hits)
                    key = gain, bool(saved)
                    old = best.get(key)
                    if old is None or (charge, -saved) < (old[1], -old[2]):
                        best[key] = gain, charge, saved
                    if (not i and saved) or whole:
                        break
        return sorted(best.values())


def frontier(choices, limit):
    """Select zero or one option per source. Keep only minimum debits for each state."""
    current = {(0, False): (0, 0, 0)}
    for key in choices:
        result = current.copy()
        for benefit, charge, saved in key:
            require(charge > 0 and saved >= 0, "invalid contribution")
            for (gain, positive), (held, value, count) in current.items():
                total = charge + held
                if total > limit:
                    continue
                state = gain+benefit, positive or bool(saved)
                item = total, value-saved, count+1
                if state not in result or item < result[state]:
                    result[state] = item
        current = result
    return sorted((gain, debit, -saved, count)
                  for (gain, positive), (debit, saved, count) in current.items() if positive)


def decision(options, debit, uncached, baseline):
    threshold = uncached-baseline
    require(threshold >= 0, "free budget worse than uncached competing debit")
    # A positive saving is compulsory. The largest call benefit may still be negative.
    held = [row for row in options if row[1] <= debit]
    upper = held[-1] if held else None
    minimum = [min((row[1] for row in options if row[0] >= threshold+i), default=None)
               for i in (0, 1)]
    result = dict(uncached=uncached, neutral=minimum[0], strict=minimum[1], best=None)
    if upper:
        reduction, charge, saved, entries = upper
        result["best"] = dict(calls=uncached-reduction, charged=charge, bytes_saved=saved,
                              entries=entries)
    return result
