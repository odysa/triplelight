"""Independent finite checks for profile, causal and shifted guarantees."""

from fractions import Fraction
from itertools import product
from math import isqrt

from .batch import Limits, Oracle, direct
from .batch_cap import compositions, hidden, pieces, regime, shifted, strongest, unit
from .batch_cap_cases import concentrated, initial, overlap, profiles, reveal, staggered, uncertain
from .validate import prove


def profile_trials():
    for profile in profiles():
        n, h = profile.n, profile.width
        reverse = profile.backward()
        start = 0
        for end in reverse:
            expected = next(i for i in range(end) if profile.last(i) >= end)
            prove(expected == start, "earlier predecessor available")
            start = end
        prove(start == n and overlap(profile, reverse) <= 2, "reverse partition")
        for d in range(1, h + 1):
            greedy = profile.augment(d).greedy()
            count = overlap(profile, greedy)
            prove(count <= pieces(h, d), "excess forward overlap")
            key = [profile.ready, h, profile.entry, profile.budget, d]
            yield "profile", key, [reverse, greedy, count]


def run(base, online, postings, cuts):
    oracle = Oracle(base, postings)
    optimum, plan = oracle.optimum()
    reference = oracle.cost(plan)
    prove(reference == direct(base, postings, plan), "bad comparator")
    prove(not reference.supported and reference.total == optimum, "expected empty support")
    actual = Oracle(online, postings).cost(cuts)
    prove(actual == direct(online, postings, cuts), "bad online price")
    prove(not actual.supported, "contradictory support")
    return reference, actual


def sharp(h, d, first, k):
    base, online, data, cuts = concentrated(h, d, first, k)
    reference, actual = run(base, online, data, cuts)
    chi = pieces(h, d)
    prove(reference.total == base.n + 16 * (k + chi), "wrong offline charge")
    prove(actual.total == base.n + 16 * chi * (k + 1), "wrong separated charge")
    prove(actual.fixed == chi * reference.fixed, "fixed price not sharp")
    return [cuts, reference, actual]


def shifted_trial(h, d, k, ends, terminal):
    base, online, data, cuts = staggered(h, d, k, ends, terminal)
    reference, actual = run(base, online, data, cuts)
    aligned = (h, *range(h + 1, base.n + 1))
    comparator = direct(base, data, aligned)
    groups = len(ends) + 1
    singles = sum(b - a == 1 for a, b in zip((0, *ends), ends))
    moves = 16 * (2 * groups - singles) - groups + singles - 1 - terminal * groups
    prove(comparator.total == base.n + 16 * (k + groups), "comparator lost alignment")
    prove(reference.total <= comparator.total, "infeasible cheaper comparison")
    prove(actual.primary == base.n + moves and actual.fixed == 16 * k * groups, "phase change")
    price = shifted(groups, singles, k)
    return [reference, actual, comparator, price]


def widths(h, k, d):
    chi = pieces(h, d)
    separated, upper = unit(h, k, d)
    prove(separated <= upper, "inconsistent prices")
    if d == 1 or k == 1:
        prove(separated == upper, "missing exact separated price")
    for participants in range(1, h + 1):
        moved = 1 if k == 1 else 2
        ratio = Fraction(k * min(chi, participants) + moved * participants, k + participants)
        limit = Fraction(chi * (k + moved), k + chi)
        prove(ratio <= limit, "maximum is not at the intersection count")

    if not regime(h, d):
        return [chi, separated, upper, None]
    words = compositions(h - 2, d)
    counts = [0, 0, 0]
    weakest = None
    for (parts, singles), weight in words.items():
        groups = parts + 1
        prove(groups >= chi and singles <= 2 * (groups - chi), "too many singleton groups")
        ratio = shifted(groups, singles, k)
        target = Fraction(chi * (k + 2), k + chi)
        counts[0 if ratio < target else 1 if ratio == target else 2] += weight
        weakest = ratio if weakest is None else min(weakest, ratio)
    if k * k >= 2 * chi:
        prove(not counts[0] and weakest == upper, "shifted lower price")
    return [chi, separated, upper, [counts, weakest]]


def unseen(h, active):
    prior = initial(h)
    cases = [uncertain(h, active, i) for i in range(8)]
    oracles = [Oracle(base, data) for base, data in cases]
    for (base, data), oracle in zip(cases, oracles, strict=True):
        cost, plan = oracle.optimum()
        prove(cost == base.n + 8 * (active + 2), "active suffix must fit")
        prove(direct(base, data, plan) == oracle.cost(plan), "bad optimum witness")

    def trial(part, position):
        base, data = cases[position]
        cuts, residual = reveal(part, position, base.n)
        charged = oracles[position].cost(cuts)
        prove(charged == direct(base, data, cuts) and not charged.supported, "online bill")
        extra = min(active - 1, h - residual)
        prove(charged.total == base.n + 8 * (active + 2 * (1 + extra)), "wrong extra cuts")
        return extra

    mean = Fraction((active - 1) * (2 * h - active), 2 * h)
    words = []
    for part in prior.partitions():
        penalties = [trial(part, i) for i in range(8)]
        prove(sum(penalties) >= (8 - h + 1) * mean, "finite horizon bound")
        words.append([part, penalties])
    phases = [[trial(part, i) for i in range(8)] for part in prior.phases()]
    for column in zip(*phases, strict=True):
        prove(sum(column) == h * mean, "phase does not equalize every position")
    return [words, phases]


def envelope(h, k):
    terms = []
    for active in range(1, h + 1):
        penalties = sum(min(active - 1, h - stop) for stop in range(1, h + 1))
        value = 1 + Fraction(k * penalties, h * (k + active))
        prove(value == hidden(h, k, active), "wrong randomized price")
        terms.append(value)
    value, neg = strongest(h, k)
    prove(max(terms) == value and terms.index(value) + 1 == -neg, "bad critical width")
    return [terms, -neg, value]


def panel():
    yield from profile_trials()
    for h in range(1, 7):
        for d, first, k in product(range(1, h + 1), range(1, h + 1), (1, 2, 4)):
            yield "concentrated", [h, d, first, k], sharp(h, d, first, k)
    for h in range(4, 9):
        for d in range(1, h + 1):
            if regime(h, d):
                critical = 1 + isqrt(2 * pieces(h, d) - 1)
                prefix = Limits((h - 2,) * (h - 2), d)
                for k, ends, terminal in product(sorted({2, critical}), prefix.partitions(), (0, 1)):
                    key = [h, d, k, ends, terminal]
                    yield "shifted", key, shifted_trial(*key)
    for h, k in product(range(1, 17), repeat=2):
        for d in range(1, h + 1):
            yield "widths", [h, k, d], widths(h, k, d)
        yield "envelope", [h, k], envelope(h, k)
    for h in (2, 3, 4):
        for active in range(1, h + 1):
            yield "unseen", [h, active], unseen(h, active)
