"""Whole-key and clipped primary groups over one ascending POS sweep."""
from typing import NamedTuple

from frame_transfer import CAP
from stream_certificate import require


class Key(NamedTuple):
    start: int
    end: int
    clipped: int
    calls: int
    full: int
    ceiling: int


def groups(words, chosen, lo, hi, cap):
    used = calls = 0
    for i in range(lo, hi):
        width = 22 if chosen is not None and chosen[i] else (words[i] >> 23 & 8191)
        if used == 0 or used+width > cap:
            used = 0
            calls += 1
        used += width
    return calls


def active(words, cap=CAP):
    """Only over-cap all-inline intervals can change their primary cost."""
    keys = []

    def close(lo, hi, width, maximum):
        if width > cap:
            skip = int(bool(words[lo] >> 36 & 255))
            count = groups(words, None, lo, hi, cap)
            clipped = groups(words, None, lo+skip, hi, cap) if skip else count
            ceiling = (count*cap-width)//(cap-maximum)
            keys.append(Key(lo, hi, skip, count, clipped, ceiling))

    first = used = biggest = 0
    for i, word in enumerate(words):
        size = word >> 23 & 8191
        require(22 < size and 2*size <= cap, "requires the half-cap condition")
        save = size-22 if word >> 45 & 16383 else 0
        if not word >> 44 & 1:
            if used > cap:
                close(first, i, used, biggest)
            first, used, biggest = i, 0, 0
        used += size
        if save > biggest:
            biggest = save
        if word >> 36 & 255:
            if used > cap:
                close(first, i+1, used, biggest)
            first, used, biggest = i, size, save
    close(first, len(words), used, biggest)
    return keys


def reductions(words, chosen, keys, cap):
    savings = {}
    for key in keys:
        lo, hi = key.start, key.end
        cold = key.calls-groups(words, chosen, lo, hi, cap)
        held = key.full-groups(words, chosen, lo+1, hi, cap) if key.clipped else cold
        require(cold >= 0 and held >= 0, "nonmonotone primary charge")
        savings[lo, hi] = cold, held
    return savings


class Charges:
    def __init__(self):
        self.keys = self.separate = self.full = self.worst = self.best = 0
        self.adverse = self.peak = self.loss = 0

    def record(self, cold, clipped, times=1):
        self.keys += times
        self.separate += times*cold
        self.full += times*clipped
        high, low = (cold, clipped) if cold >= clipped else (clipped, cold)
        self.worst += times*high
        self.best += times*low
        if high > 0:
            self.adverse += times
            self.loss += times*high
            self.peak = max(self.peak, high)

    def close(self, totals, first, last, total, removed, call):
        a, b = totals.pop((first, last), (0, 0))
        self.record(total-call*a, total-removed-call*b)


def charge(words, chosen, keys, call, cap=CAP):
    """One honest charge per occurrence, corrected by actual primary savings on long keys."""
    gains = reductions(words, chosen, keys, cap)
    out = Charges()
    start = amount = held = 0
    for i, word in enumerate(words):
        if i and not word >> 44 & 1:
            out.close(gains, start, i, amount, held, call)
            start, amount, held = i, 0, 0
        value = 0
        if chosen[i]:
            value = (word >> 45 & 16383)+call+22-(word >> 23 & 8191)
            amount += value
        repeats = word >> 36 & 255
        if repeats:
            out.close(gains, start, i+1, amount, held, call)
            if repeats > 1:
                out.record(value, 0, repeats-1)
            start, amount, held = i, value, value
    if words:
        out.close(gains, start, len(words), amount, held, call)
    require(not gains, "unmatched active interval")
    return vars(out)
