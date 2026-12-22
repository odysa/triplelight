"""Frozen ordering proxies learned only from already acquired scalar answers."""
from collections import Counter, defaultdict
from fractions import Fraction

from .factor_span import Quotient, require


def middle(hist):
    """Lower median, preserving multiplicities without expanding repeated observations."""
    left = sum(hist.values())
    if not left:
        return 1
    for value, copies in sorted(hist.items()):
        left -= 2 * copies
        if left <= 0:
            return value
    raise ValueError("invalid histogram")


def factors(rows):
    return sorted({x for row in rows.values() for x in row})


def row_estimate(rows, known):
    terms = {}
    for label, value in known.items():
        term = rows[label]
        require(terms.setdefault(term, value) == value, "disagreeing component evidence")
    names = factors(rows)
    space = Quotient(((x,) for x in names), terms)
    sizes = {}
    for x in names:
        if (x,) in space.zero:
            sizes[x] = 0
            continue
        anchor, weight = space.lookup[(x,)]
        if not anchor:
            require(weight.denominator == 1, "fractional independent length")
            sizes[x] = weight.numerator
    fallback = middle(Counter(n for n in sizes.values() if n))
    return {x: sizes.get(x, fallback) for x in names}, len(sizes)


def work_estimate(rows, copies, paid):
    totals = Counter()
    by_name = defaultdict(Counter)
    for key, cost in paid.items():
        unit = Fraction(cost, len(rows[key]) * copies[key])
        for x in rows[key]:
            by_name[x][unit] += copies[key]
            totals[unit] += copies[key]
    fallback = middle(totals)
    return {x: middle(by_name[x]) if x in by_name else fallback for x in factors(rows)}, len(by_name)


def rankings(labels, rows, copies, parsed, known, paid, chronology):
    lengths, solved = row_estimate(rows, known)
    work, calibrated = work_estimate(rows, copies, paid)
    measurements = dict(factors=len(lengths), sizes=solved, work=calibrated,
                        known=len(known), trained=len(paid))

    def estimated(scores):
        return sorted(labels, key=lambda k: (copies[k] * sum(scores[x] for x in rows[k]), k))

    return dict(label=sorted(labels), chronology=sorted(labels, key=chronology.__getitem__),
                atoms=sorted(labels, key=lambda k: (sum(len(c.required) for c in parsed[k]), k)),
                rows=estimated(lengths), work=estimated(work)), measurements
