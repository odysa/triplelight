"""Necessary coefficient constraints when a query adds one private OPTIONAL branch."""

from dataclasses import dataclass

from .frontier import require


@dataclass(frozen=True)
class Segment:
    missing: int
    active: int
    excess: int
    cap: int
    global_size: int
    degree: int

    def interval(self, total):
        """Possible old corrected mass on rows with the new link in the interval model."""
        require(type(total) is int)
        first = max(self.active, total - self.cap * self.missing)
        last = min(self.active * self.cap, total - self.missing)
        require(first <= last)
        return first, last

    def extended(self, retained):
        """Range of the new active coefficient at fixed retained mass."""
        if not self.active:
            require(retained == 0 and self.excess == 0)
            return 0, 0
        require(self.active <= retained <= self.active * self.cap)
        low_weight = max(1, retained - (self.active - 1) * self.cap)
        high_weight = min(self.cap, retained - (self.active - 1))
        return retained + self.excess * low_weight, self.degree * retained + self.excess * high_weight

    def predict(self, total):
        """Optimize over the breakpoints without enumerating masses or RDF IDs."""
        first, last = self.interval(total)

        def clip(value):
            return min(last, max(first, value))

        knots = {first, last, clip((self.active - 1) * self.cap + 1), clip(self.cap + self.active - 1)}
        pieces = [(self.global_size * (total - y), self.extended(y)) for y in knots]
        return min(z + lo for z, (lo, _) in pieces), max(z + hi for z, (_, hi) in pieces)

    def compatible(self, total, absent, present):
        first, last = self.interval(total)
        retained = total - absent
        if first <= retained <= last:
            low, high = self.extended(retained)
            return low <= present <= high
        return False


def segments(profile):
    size = max(1, profile.edges)
    degree = profile.edges - profile.owners + 1
    n = len(profile.short)
    for mask, mass in enumerate(profile.short):
        missing = profile.long[mask]
        active = mass - missing
        extra = profile.long[mask + n] - active
        k = mask.bit_count()
        yield size ** (n.bit_length() - 1 - k), Segment(missing, active, extra, degree ** k, size, degree)


def assessment(profile, shorter, longer):
    """Return distinct failures at the scalar and coefficient levels."""
    n = len(profile.short)
    require(len(shorter) == n and len(longer) == 2 * n)
    require(all(type(v) is int and v >= 0 for v in (*shorter, *longer)))
    low, high, total, failures = 0, 0, 0, 0
    for mask, (scale, segment) in enumerate(segments(profile)):
        a, b = segment.predict(shorter[mask])
        low += a * scale
        high += b * scale
        missing, active = longer[mask], longer[mask + n]
        total += (missing * segment.global_size + active) * scale
        failures += not segment.compatible(shorter[mask], missing, active)
    return dict(low=low, high=high, outside=not low <= total <= high, masks=n, violations=failures)
