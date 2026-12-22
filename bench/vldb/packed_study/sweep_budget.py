"""Bound a whole-sweep read debit by a fractional threshold without sorting the ranks."""
from array import array

from stream_certificate import MAX, require


BITS = 15
BUCKETS = 1 << BITS
END = 1 << (3*BITS)
HIGHEST = MAX-22
UNIT = HIGHEST*HIGHEST


def slope(weight, saving):
    return weight*UNIT//saving


def local(words, mask, call):
    """Safe per occurrence, ignoring all primary request savings."""
    reserve = gain = 0
    for i, word in enumerate(words):
        d = word >> 45 & 16383
        s = (word >> 23 & 8191)-22
        if d and d+call <= s:
            mask[i] = 1
            gain += s
            reserve += s-d-call
        else:
            mask[i] = 0
    return gain, reserve


class Threshold:
    """One prefix of the exact positive-price order, tracked in integer arithmetic."""
    def __init__(self, saving, available):
        self.available = available
        self.gain = saving
        self.key = 0
        self.upper = None

    def descend(self, weight, saving, last):
        for i, value in enumerate(weight):
            if value > self.available:
                self.key = self.key*BUCKETS + i
                if last:
                    self.upper = self.gain + self.available*saving[i]//value
                return
            self.available -= value
            self.gain += saving[i]
        self.key, self.upper = END, self.gain


def boundaries(words, call, saving, reserve, extra):
    """Compute the fractional optima for the safe debit and a relaxation of true calls."""
    require(0 <= call <= 256 and extra >= 0, "unpriced search domain")
    safe = Threshold(saving, reserve)
    outer = Threshold(saving, reserve+extra)
    for shift in (2*BITS, BITS, 0):
        active = {p.key for p in (safe, outer) if p.upper is None}
        if not active:
            break
        bins = {key: (array("Q", [0])*BUCKETS, array("Q", [0])*BUCKETS) for key in active}
        for word in words:
            donor = word >> 45 & 16383
            if not donor:
                continue
            gain = (word >> 23 & 8191)-22
            price = donor+call-gain
            if price <= 0:
                continue
            debit = price*((word >> 36 & 255)+1)
            code = slope(debit, gain)
            require(code < END, "excessive price key")
            target = bins.get(code >> (shift+BITS))
            if target is not None:
                digit = code >> shift & (BUCKETS-1)
                target[0][digit] += debit
                target[1][digit] += gain
        for threshold in (safe, outer):
            if threshold.upper is None:
                threshold.descend(*bins[threshold.key], shift == 0)
    return safe, outer


def choose(words, mask, call, seed, reserve, extra):
    """Round at the boundary ratio, then spend any residue in physical rank order."""
    safe, outer = boundaries(words, call, seed, reserve, extra)
    saving, left = seed, reserve
    tie, open_tie = safe.available, True
    for i, word in enumerate(words):
        d = word >> 45 & 16383
        if not d or mask[i]:
            continue
        width = (word >> 23 & 8191)-22
        use = ((word >> 36 & 255)+1)*(d+call-width)
        key = slope(use, width)
        pick = key < safe.key
        if key == safe.key and open_tie:
            open_tie = pick = tie >= use
            if pick:
                tie -= use
        if pick:
            mask[i] = 1
            saving += width
            left -= use
    require(left >= 0 and (safe.key == END or left == tie), "threshold arithmetic mismatch")
    prefix = saving
    if left:
        for i, word in enumerate(words):
            d = word >> 45 & 16383
            if not d or mask[i]:
                continue
            width = (word >> 23 & 8191)-22
            use = ((word >> 36 & 255)+1)*(d+call-width)
            if use <= left:
                mask[i] = 1
                left -= use
                saving += width
    require(0 <= safe.upper-prefix < HIGHEST and prefix <= saving <= safe.upper <= outer.upper,
            "bad fractional bracket")
    return dict(reserve=reserve, prefix=prefix, saving=saving, residue=left,
                safe_upper=safe.upper, true_upper=outer.upper, extra=extra)
