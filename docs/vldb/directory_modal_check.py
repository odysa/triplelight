"""Cross-check the finite mode bound and its concrete ternary codec."""

from collections import Counter
from fractions import Fraction
from itertools import combinations, product
from math import ceil, comb
from pathlib import Path
from random import Random

from .directory_levels import Levels
from .directory_modal import Omission, Ternary, load
from .directory_rate import require


def histogram(c, m):
    """All symbol counts with their exact multinomial weights, no mode rule."""
    maxima = Counter()

    def visit(symbols, left, largest, weight):
        if symbols == 1:
            maxima[max(left, largest)] += weight
            return
        for n in range(left + 1):
            visit(symbols - 1, left - n, max(largest, n), weight * comb(left, n))

    visit(c, m, 0, 1)
    require(maxima.total() == c ** m, "word count")
    return maxima


def capacity(c, t):
    m = c * (t - 1) + 1
    words = histogram(c, m)
    need = Fraction()
    masses = slots = 0
    for h in range(t, m + 1):
        masses += words[h]
        slots += c * comb(m, h)
        need = max(need, Fraction(masses, slots))
        if c == 3:
            require(words[h] == c * comb(m, h) * load(m, h), "cyclic tie balance")
    return need


def hall():
    levels = 0
    for t in range(3, 35):
        code = Ternary(t)
        need = capacity(3, t)
        require(code.bottleneck == need == Levels(3, t).bottleneck, "two-level reduction")
        cap = 1 << code.width
        require(cap // 2 < need <= cap, "exact binary width")
        levels += code.m - t + 1
    for c, t in ((4, 4), (4, 5), (5, 5)):
        require(capacity(c, t) == Levels(c, t).bottleneck, "larger alphabets")
    return levels


def quotas():
    routes = 0
    for p, q in product(range(2, 6), range(1, 7)):
        m = p + q - 1
        for excess in range(1, 2 * p + 1):
            rule = Omission(m, p, excess)
            loads = Counter()
            seen = set()
            for indices in combinations(range(m), p):
                mask = sum(1 << i for i in indices)
                for ordinal in range(excess):
                    lower, rank = rule.drop(mask, ordinal)
                    require((lower, rank) not in seen, "incoming collision")
                    seen.add((lower, rank))
                    loads[lower] += 1
                    require(rule.restore(lower, rank) == (mask, ordinal), "quota inverse")
                    routes += 1
            top = (q * excess + p - 1) // p
            require(max(loads.values()) == top, "unbalanced quota")
            require(all(0 <= rank < loads[mask] for mask, rank in seen), "incoming gap")
    return routes


def cascades():
    rng = Random(99202)
    counts = Counter()
    for c, t, unplaced in ((4, 6, 0), (5, 5, 0), (10, 15, 0), (10, 25, 6),
                           (11, 24, 3), (13, 16, 7)):
        levels = Levels(c, t)
        minimum = ceil(levels.bottleneck)
        require(levels.overflow(minimum)[t] == unplaced, "unplaced slots at minimum")
        limit, _ = levels.allocated
        require(limit == minimum + bool(unplaced), "extra slot")
        require((limit - 1).bit_length() == (minimum - 1).bit_length(), "slot crossed width")
        for j in range(t, len(levels.loads)):
            size = levels.loads[j]
            for _ in range(16):
                mask = sum(1 << i for i in rng.sample(range(levels.m), j))
                for original in (0, size - 1, min(size - 1, limit), rng.randrange(size)):
                    lower, ordinal = levels.place(mask, original)
                    require(lower & mask == lower and lower.bit_count() >= t, "layer coverage")
                    require(0 <= ordinal < limit, "layer capacity")
                    require(levels.recover(lower, ordinal) == (mask, original), "layer inverse")
                    counts[j - lower.bit_count()] += 1
    return counts


def roundtrip(code, word, *, lookup=False):
    image = code.encode(word)
    require(0 <= image < 3 << (code.m + code.width), "image width")
    require(code.decode(image) == word, "word recovery")
    mode = image >> (code.m + code.width)
    hits = 0
    for j, value in enumerate(word):
        flag = (image >> j) & 1
        require(not flag or value == mode, "incorrect fast answer")
        hits += flag
        if lookup:
            require(code.lookup(image, j) == (value, bool(flag)), "reader")
    require(hits >= code.t, "fast-answer guarantee")
    return image, hits


def small():
    code = Ternary(3)
    images = set()
    for values in product(range(3), repeat=code.m):
        image, _ = roundtrip(code, values, lookup=True)
        images.add(image)
    require(len(images) == 3 ** code.m, "merged encodings")
    return len(images)


def sample():
    rng = Random(1928544)
    counts = Counter()
    for t in (4, 5, 6, 7, 11, 26, 27, 28, 29, 32, 64, 128):
        code = Ternary(t)
        for _ in range(96):
            word = tuple(rng.choices(range(3), k=code.m))
            _, hits = roundtrip(code, word)
            counts["words"] += 1
            counts["hidden"] += hits < max(Counter(word).values())
    return counts


def boundaries():
    """Visit both endpoints of the selected nonempty omission intervals."""
    rng = Random(34409)
    counts = Counter()
    for t in (26, 27, 28, 500):
        code = Ternary(t)
        p, q = t + 1, code.m - t
        cap = 1 << code.width
        spare = cap - load(code.m, t)
        extra = load(code.m, p) - cap
        require(extra > 0 and (q * extra + p - 1) // p <= spare, "overflow prices")
        for _ in range(4):
            ones = sorted(rng.sample(range(code.m), p))
            mask = sum(1 << i for i in ones)
            labels = range(p) if t <= 28 else (0, 1, p // 2, p - 1)
            for label in labels:
                first = label * extra // p
                stop = (label + 1) * extra // p
                if first == stop:
                    continue
                for offset in (first, stop - 1):
                    image = code._pack(1, mask, cap + offset)
                    lower = image & ((1 << code.m) - 1)
                    require(lower.bit_count() == t and lower & mask == lower, "omission")
                    require(code._unpack(image) == (1, mask, cap + offset), "inverse")
                    if label in (0, p - 1) and t <= 28:
                        word = code.decode(image)
                        require(code.encode(word) == image, "re-encoding")
                        dropped = (lower ^ mask).bit_length() - 1
                        require(code.lookup(image, dropped) == (1, False), "slow mode")
                        counts["suppressed"] += 1
                    counts["endpoints"] += 1
    return counts


def audit():
    table = []
    for line in Path(__file__).with_name("directory-modal.md").read_text().splitlines():
        if line.startswith("| ") and line[2].isdigit():
            row = list(map(int, line.strip("|").split("|")))
            code = Ternary(row[0])
            t, m = code.t, code.m
            suffix = (max(load(m, t), load(m, t + 1)) - 1).bit_length()
            total = 2 + m + code.width
            require(row == [t, m, m - t, suffix, code.width, total, (total + 7) // 8],
                    "finite mode table")
            table.append(t)
    require(table == [3, 5, 7, 26, 27, 28, 29, 32, 64, 128], "finite table rows")
    print(f"mode loads        {hall():,} ternary levels, 3 larger cases")
    routes, trials = quotas(), cascades()
    require(routes == 37688 and trials == {0: 1182, 1: 173, 2: 53}, "routing coverage")
    print(f"mode routes       {routes:,} quotas, cascades by length {dict(trials)}")
    random, ends = sample(), boundaries()
    require(random["words"] == 1152 and random["hidden"] == 0, "random sample coverage")
    require(ends == dict(suppressed=48, endpoints=704), "boundary coverage")
    print(f"mode codec        {small():,} complete words, sample {dict(random)}")
    print(f"mode boundaries   {dict(ends)}")


if __name__ == "__main__":
    audit()
