"""Integer counting certificates for the 82-column, four-state example."""

from functools import cache
from itertools import combinations_with_replacement, product
from math import comb, prod

from .directory_rate import require


M, T, W = 82, 28, 133
K = 1 << (W - M)
WORDS = 3 ** M


@cache
def bounded(n, a, b, c):
    """Words whose three symbol counts are at most a, b, c."""
    return sum(comb(n, i) * comb(n - i, j) for i in range(a + 1)
               for j in range(max(0, n - i - c), min(n - i, b) + 1))


def histograms(n):
    for a in range(n, -1, -1):
        for b in range(min(n - a, a), -1, -1):
            if 0 <= n - a - b <= b:
                yield a, b, n - a - b


@cache
def binomial_prefix(n):
    prefix = [0]
    for k in range(n + 1):
        prefix.append(prefix[-1] + comb(n, k))
    return prefix


@cache
def completions(a, b, c, limit, spare):
    """Two remaining letters. Only the final b and c blocks can match D."""
    prefix = binomial_prefix(a)
    total = 0
    for y in range(min(b, spare) + 1):
        for z in range(min(c, spare - y) + 1):
            # The second letter appears x + y + c - z times.
            base = y + c - z
            lo, hi = max(0, a + b + c - limit - base), min(a, limit - base)
            if lo <= hi:
                total += comb(b, y) * comb(c, z) * (prefix[hi + 1] - prefix[lo])
    return total


def exact_masks(hist, j, limit, spare, capacity):
    """All qualifying words with j first letters and their clipped mass."""
    a, b, c = hist
    total = clipped = 0
    for x in range(max(0, j - b - c), min(j, a) + 1):
        for y in range(max(0, j - x - c), min(j - x, b) + 1):
            z = j - x - y
            ways = comb(a, x) * comb(b, y) * comb(c, z)
            load = completions(a - x, b - y, c - z, limit, spare - x)
            total += ways * load
            clipped += ways * min(load, capacity)
    return total, clipped


def star(hist):
    words = sum(exact_masks(hist, j, 29, 27, K)[0] for j in range(24, 30))
    slots = 3 * K * comb(M, T)
    for i in range(3):
        rotated = hist[i:] + hist[:i]
        slots += exact_masks(rotated, 29, 29, 27, K)[1]
    return words - slots


def concentrated():
    # The duplicate prediction changes at most once. Count by the last letter.
    same = bounded(82, 27, 29, 29)
    changed = (bounded(81, 26, 29, 29) + bounded(81, 26, 28, 29)
               + bounded(81, 27, 29, 28))
    return min(same, changed) - 2 * K * (comb(82, 28) + comb(82, 29))


def exceptional():
    words = 2 * bounded(81, 26, 29, 29) + bounded(81, 27, 29, 29)
    return words - 2 * (2 * K) * sum(comb(81, j) for j in range(27, 30))


def full():
    return bounded(81, 27, 28, 28) - K * (comb(81, 27) + 2 * comb(81, 28))


def low(n, groups, forced, ceiling, threshold):
    """Independent core addresses and one ordinary trigger per extra group."""
    masks = 0
    for bits in product((0, 1), repeat=len(groups)):
        hits = forced + sum(k * v for k, v in zip(groups, bits))
        masks += sum(comb(n, j) for j in range(T - hits, min(ceiling, threshold - hits) + 1))
    return masks << (W - n - len(groups))


def partitions(n, upper=3):
    if n == 0:
        yield ()
    for k in range(1, min(n, upper) + 1):
        for rest in partitions(n - k, k):
            yield (k, *rest)


@cache
def extra(n, active, forced):
    return max(low(n, groups, forced, 27 if forced else 29, 29) for groups in partitions(active))


def special_columns(count):
    """On each special column B, C and D predict 1, 2 or nothing."""
    forced = [preds for preds in product((-1, 1, 2), repeat=3) if preds.count(2) >= count]
    ordinary = [(b, 1, 2) for b in (-1, 1, 2)]
    for f in range(1, count + 1):
        for first in combinations_with_replacement(forced, f):
            for rest in combinations_with_replacement(ordinary, count - f):
                yield f, first + rest


def one_forced(f, columns):
    n = M - len(columns)
    words = 0
    for letters in product(range(3), repeat=len(columns)):
        b, c, d = (sum(x == y for x, y in zip(letters, role)) for role in zip(*columns))
        # A forced column always replies on 0 and at most one other letter.
        # We grant it 1 even if its actual support contains only 0.
        a = -M if 2 in letters[:f] else f + letters[f:].count(0)
        words += bounded(n, min(27 - b, 29 - a), 29 - c, 29 - d)
    slots = extra(n, len(columns) - f, f)
    for role in (1, 2):
        slots += extra(n, sum(item[role] != -1 for item in columns), 0)
    return words - slots


def profiles():
    """Inactive columns and groups of size at least two lose at most two addresses."""
    for inactive in range(3):
        for groups in ((), (2,), (2, 2), (3,)):
            if inactive + sum(groups) - len(groups) <= 2:
                yield inactive, groups


def branch_counts(groups):
    for split in product(*(range(size // 2 + 1) for size in groups)):
        yield tuple((a, size - a) for a, size in zip(split, groups))


def ordinary(inactive, branches):
    """Upper bound for a state with no forced column and at least 80 addresses."""
    n = M - inactive - sum(a + b for a, b in branches)
    masks = sum(comb(n, j)
                for hits in product(*branches) for j in range(T - sum(hits), 31 - sum(hits)))
    slots = masks << (W - n - len(branches))
    # For a zero branch assign words to their largest possible hit count.
    # When both branches score, counting their compatible words separately is safe.
    weights = [((a, 3 ** b - (a == 0)), (b, 3 ** a)) for a, b in branches]
    high = 0
    for choice in product(*weights):
        lower = 31 - sum(j for j, weight in choice)
        ways = prod(weight for j, weight in choice)
        high += ways * sum(comb(n, j) << (n - j) for j in range(lower, n + 1))
    return slots + 3 ** inactive * high


def slice(n, hits):
    """Fix u and leave 81 - n other letters unconstrained."""
    return 3 ** (81 - n) * comb(n, hits) * (1 << (n - hits))


def high(n):
    return sum(slice(n, j) for j in range(30, n + 1))


def two_forced(single):
    for (a, g), (b, h) in product(profiles(), repeat=2):
        if a + b + sum(g + h) - len(g + h) > 2:
            continue
        shared = (high(79) + 8 * (slice(79, 29) // 9)
                  + ((a == 0) + (b == 0)) * (slice(79, 28) // 9))
        capacity = shared + 2 * single
        for missing, groups in ((a, g), (b, h)):
            n = 81 - missing - sum(groups)
            capacity += low(n, groups, 1, 29, 30) + high(81 - missing)
        yield WORDS - capacity


def audit():
    regular = [ordinary(a, bits) for a, g in profiles() for bits in branch_counts(g)]
    single = max(regular)
    require(single == sum(comb(82, j) * min(K, 1 << (82 - j)) for j in range(T, 83)),
            "ordinary upper bound")
    results = {
        "exceptional": [exceptional()],
        "concentrated": [concentrated()],
        "full": [full()],
        "one forced": [one_forced(f, cases) for n in (1, 2, 3) for f, cases in special_columns(n)],
        "two forced": list(two_forced(single)),
        "ordinary": [star(hist) for hist in histograms(82) if hist[0] <= 80],
    }
    for name, gaps in results.items():
        least = min(gaps)
        require(least > 0, f"four-state obstruction {name}")
        print(f"{name:14s} {len(gaps):3d}  {least}  {least / WORDS:.8f}")
    completions.cache_clear()


if __name__ == "__main__":
    audit()
