"""Independent cost and support checks for the batch partition oracle."""

from fractions import Fraction
from itertools import product

from . import batch_cases as cases
from .batch import Limits, Oracle, block_ratio, deterministic, direct, random_phase
from .validate import prove


def inspect(lanes, data, exhaustive=False):
    oracle = Oracle(lanes, data)
    n, h, k = lanes.n, lanes.width, len(data.fixed)
    supported = bool(set.intersection(set(data.centers()), *map(set, data.fixed)))
    value, cuts = oracle.optimum()
    best = oracle.cost(cuts)
    prove(best.total == value and best.supported == supported, "invalid oracle witness")
    record = dict(optimum=[cuts, best])
    if exhaustive:
        all_bills = []
        for part in lanes.partitions():
            billed = oracle.cost(part)
            truth = direct(lanes, data, part)
            prove(billed == truth and truth.supported == supported, "interval price or support")
            all_bills.append([part, truth])
        prove(min(b.total for _, b in all_bills) == value, "partition optimum")
        record["all"] = all_bills

    single = oracle.cost(tuple(range(1, n + 1)))
    greedy = oracle.cost(lanes.greedy())
    prove(single.supported == greedy.supported == supported, "false support")
    record.update(single=single, greedy=greedy)
    if not supported:
        prove(greedy.primary <= 2 * best.primary and greedy.fixed <= 2 * best.fixed, "greedy bound")
        unit = Fraction(h * (k + 1), h + k)
        prove(single.total <= unit * value, "singleton bound")
        choice = single if k > 1 and unit < 2 else greedy
        prove(choice.total <= deterministic(h, k) * value, "deterministic guarantee")
    if h <= 2 or lanes.all_ready:
        bills = [oracle.cost(part) for part in lanes.phases()]
        prove(len(bills) == h and all(b.supported == supported for b in bills), "phase cover")
        record["phases"] = bills
        if not supported:
            prove(sum(b.total for b in bills) <= h * random_phase(h, k) * value, "phase guarantee")
    return oracle, record


def releases(m, k):
    n = 2 * m + 2
    total = 0
    rows = []
    for offset in range(m):
        lanes, data = cases.alternating(m, offset, k)
        oracle, record = inspect(lanes, data, m <= 4)
        optimum = n + (k + 3) * 64
        prove(record["optimum"][1].total == optimum, "active triple must fit")
        for cuts, price in record.get("all", ()):
            extra = sum(p in cuts for p in (2 * offset + 2, 2 * offset + 3))
            prove(price.total == optimum + k * 64 * extra, "triple cost")
        rows.append(record)
        total += oracle.cost(lanes.greedy()).total - optimum
    if m <= 4:
        for cuts in lanes.partitions():
            prove(sum(1 < p < n for p in cuts) >= m - 1, "too few forced cuts")
    prove(total >= (m - 1) * k * 64, "mean release price")
    return rows


def opponents(h, k):
    lanes = Limits((8,) * 8, h)
    for cuts in lanes.partitions():
        kind, data = cases.attack(lanes, cuts, k)
        oracle, record = inspect(lanes, data)
        price = oracle.cost(cuts)
        prove(price == direct(lanes, data, cuts), "attack bill")
        if kind == "bridge":
            groups = [(i, j) for i, j in lanes.spans(cuts) if j - i >= 2]
            prove(groups and price.total == 8 + (k + 2) * 32 * len(groups), "parity bridge")
            for (_, end), (start, _) in zip(groups, groups[1:]):
                prove(start + 2 - end <= h, "unreachable neighbor")
                prove(data.primary[end - 1] == data.primary[start], "colors do not match")
        else:
            count = sum(map(bool, data.primary))
            prove(price.total == 8 + (k + 1) * count * 32, "concentrated attack")
            prove(record["optimum"][1].total == 8 + (k + count) * 32, "concentrated optimum")
        yield cuts, kind, price, record


def coefficients(h, k, run):
    terms = []
    for length in range(1, h + 1):
        shifted = [
            1 + int((start + length - 1) // run > 0)
            for start in range(run)
        ]
        expected = Fraction(sum(shifted) * (k + length), length * (k + run))
        prove(expected == block_ratio(length, run, k), "uniform hidden run shift")
        terms.append(expected)
    if k >= h and h == run:
        prove(min(terms) == random_phase(h, k), "random lower versus all lengths")
    return terms


def early(m, q, k):
    a, b = cases.witnesses(m, q, k)
    prove(a.fixed == b.fixed, "different visible fixed postings")
    for x, y in zip(a.primary, b.primary, strict=True):
        prove(len(x) == len(y) == q + 2 * m, "different lengths")
        prove(x[:m] == y[:m] and x[q + m:] == y[q + m:], "different endpoints")
    lanes = Limits((2, 2), 2)
    first, second = [inspect(lanes, data, True)[1] for data in (a, b)]
    small = (m + 1) * (k + 1)
    large = (m + 1) * (k + 2)
    prove(first["single"].total == small and second["greedy"].total == large, "cheap placements")
    x, y = first["greedy"].total, second["single"].total
    prove(x == large + q * (k + 1), "large-center grouping price")
    prove(y == (2 * m + q + 2) * (k + 1) - k * (m == 0), "small-center split price")
    dx, dy = Fraction(x, small) - 1, Fraction(y, large) - 1
    mass = dy / (dx + dy)
    ratio = 1 + dx * mass
    prove(0 < mass < 1 and ratio == 1 + dy * (1 - mass), "two-action saddle")
    prove(ratio >= Fraction(q * (k + 1), (m + 1) * (2 * k + 3)), "witness lower bound")
    return [first, second, mass, ratio]


def panel():
    for index, (lanes, data) in enumerate(cases.tiny()):
        yield "tiny", [index, lanes.n, lanes.width, len(data.fixed)], inspect(lanes, data, True)[1]
    for m, k in product((1, 2, 3, 4, 8, 16, 32), (2, 6, 7, 14)):
        for i, row in enumerate(releases(m, k)):
            yield "readiness", [m, k, i], row
    for h, k in product((2, 3, 4), (1, 2, 3)):
        for cuts, kind, price, row in opponents(h, k):
            yield "opponent", [h, k, cuts, kind, price], row
    for h, k, q, terminal in product((2, 3, 4, 8), (1, 2, 3, 4, 8), (8, 64), (False, True)):
        for run, shift, data in cases.pulses(h, k, q, terminal):
            n = len(data.primary)
            lanes = Limits((n,) * n, h)
            yield "phase", [h, k, q, terminal, run, shift], inspect(lanes, data)[1]
    for h, k in product((2, 3, 4, 8), (2, 3, 4, 8)):
        ratio = max(block_ratio(h, r, k) for r in (h - 1, h))
        prove(ratio == random_phase(h, k), "phase parity lower")
        for run in (h - 1, h):
            yield "limit", [h, k, run], coefficients(h, k, run)
    for k, m, q in product((1, 2, 8), (0, 1, 4), (1, 2, 8, 64, 512)):
        yield "early", [k, m, q], early(m, q, k)
