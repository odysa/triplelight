"""Exact inspection game and rational checks for the word-width extension."""
from fractions import Fraction
from functools import cache
import json


@cache
def game(positives, negatives, excess, gap):
    """Minimize the worst remaining probes. Gap is positive score minus negative score."""
    if not positives or not negatives:
        return 0
    outcomes = {gap + 3*(2*i-excess) > 0 for i in range(excess+1)}
    if len(outcomes) == 1:
        return 0
    # Labels within one class are indistinguishable before inspection.
    # An adversary may allocate any share of the remaining excess to the probe.
    pos = max(game(positives-1, negatives, excess-i, gap+3*i) for i in range(excess+1))
    neg = max(game(positives, negatives-1, excess-i, gap-3*i) for i in range(excess+1))
    return 1+min(pos, neg)


def width(bits, limit):
    full = Fraction(7*(bits+1), 6*bits)
    certified = 1+Fraction(3*bits*(bits+7), 18*bits*bits+16)
    checked = 0
    for d in range(1, limit+1):
        w = d//bits
        for r in range((d-w)//2+1):
            # Rational lower bounds on each comparator. Verify all feasible r.
            common = d + 2*((d+bits-1)//bits) + 4*r
            relaxed = Fraction(3*bits+14, 3*bits)*d + Fraction(12*bits-16, 3*bits)*r
            if (1+Fraction(r+4*w, common) > full
                    or 1+Fraction(r+4*w, relaxed) > certified):
                raise AssertionError("word-width inequality failed")
            checked += 1
    for m in (1, 2, 3, 8, 64, 500):
        d = 2*bits*m
        extra = (bits+7)*m
        best = d+4*m+4*(bits-1)*m
        if 1+Fraction(extra, best) != full:
            raise AssertionError("complete witness failed")
        n = d + 8*m//3 + 1
        hard = d+2*((n+bits-1)//bits)+4*(bits-1)*m
        if 1+Fraction(extra, hard) >= certified:
            raise AssertionError("finite certified witness must approach from below")
    return dict(complete=str(full), certified=str(certified), inequality_checks=checked,
                limiting_probe_floor=str(1+Fraction(bits-1, 6*bits+4)))


def audit(pending=10, excess=12, labels=256):
    checked = ambiguous = 0
    for p in range(pending+1):
        for q in range(pending+1-p):
            for e in range(excess+1):
                for gap in range(-3*e-2, 3*e+3):
                    exact = game(p, q, e, gap)
                    expected = min(p, q) if gap-3*e <= 0 < gap+3*e else 0
                    if exact != expected:
                        raise AssertionError("adaptive decision tree beats or misses the proposed bound")
                    checked += 1
                    ambiguous += exact > 0
    return dict(max_pending=pending, max_excess=excess, games=checked, ambiguous=ambiguous,
                labels_through=labels, widths={str(b): width(b, labels) for b in (16, 24, 32, 48, 64, 96)})


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2))
