"""Independent small cases and finite checks for the fourth directory state."""

from collections import Counter
from functools import cache
from itertools import combinations, product
from math import comb

from . import directory_four as four
from .directory_rate import require


def masks():
    """List actual input words, without splitting counts into prediction blocks."""
    trials = 0
    for n, limit, spare in ((4, 3, 1), (7, 4, 2)):
        for hist in four.histograms(n):
            predictor = tuple(i for i, count in enumerate(hist) for _ in range(count))
            loads = [Counter() for _ in range(n + 1)]
            for word in product(range(3), repeat=n):
                if sum(x == y for x, y in zip(word, predictor)) > spare:
                    continue
                if max(word.count(1), word.count(2)) > limit:
                    continue
                mask = tuple(i for i, x in enumerate(word) if x == 0)
                loads[len(mask)][mask] += 1
            for j, load in enumerate(loads):
                for k in (1, 3, 17):
                    clipped = sum(min(k, weight) for weight in load.values())
                    require(four.exact_masks(hist, j, limit, spare, k) == (load.total(), clipped),
                            "enumerated words per exact mask")
                    trials += 1
    return trials


def coverage():
    """All multisets of up to seven covered columns, maximum two hits per state."""
    columns = []
    for k in (1, 2):
        for pair in combinations(range(4), k):
            choices = [(i,) for i in range(4) if i not in pair]
            if k == 2:
                choices.append(pair)
            columns.append(choices)

    def walk(start, used, possible):
        if not possible:
            require(len(used) == 7, "uncovered positions")
            never = set(range(4)) - {option[0] for col in used for option in col if len(option) == 1}
            pairs = Counter(option for col in used for option in col if len(option) == 2)
            require(never or 6 in pairs.values(), "singleton obstruction")
        if len(used) == 7:
            return 1
        visited = 1
        for i in range(start, len(columns)):
            col = columns[i]
            states = {add(prefix, option) for prefix in possible for option in col}
            visited += walk(i, used + [col], states - {None})
        return visited

    @cache
    def add(prefix, option):
        if any(prefix[i] == 2 for i in option):
            return None
        return tuple(v + (i in option) for i, v in enumerate(prefix))

    return walk(0, [], {(0, 0, 0, 0)})


def address_masks():
    """Try both equal and unequal indicators, including the extreme counts 0 and 80."""
    checked = 0
    for a in range(81):
        for pair in range(3):
            if pair > a or 2 - pair > 82 - a:
                continue
            possibilities = set()
            for inside in range(pair + 1):
                for other in range(3 - pair):
                    for take in range(min(29, a - pair + 1)):
                        rest = 28 - take - inside - other
                        u = take + inside
                        if 0 <= rest <= 80 - a + pair and u + max(0, 54 - a + u - 27) <= 27:
                            possibilities.add(inside + other == 1)
            require(possibilities == {False, True}, "distinct first addresses")
            checked += 1
    return checked


def split_masks():
    """Count low-score assignments by propagating first bit patterns one at a time."""
    checked = 0
    for n in range(79, 82):
        for count in range(83 - n):
            for groups in four.partitions(count):
                joint = Counter({0: 1})
                for k in groups + (1,) * n:
                    joint += Counter({hits + k: mult for hits, mult in joint.items()})
                free = four.W - n - len(groups)
                expected = sum(joint[j] for j in (27, 28, 29)) << free
                require(expected == four.low(n, groups, 1, 29, 30), "group weights")
                checked += 1
    return checked


def overlap():
    """Enumerate both residual positions when A and B coincide on the first 79."""
    tests = 0
    for a, b in product(product((-1, 0, 1, 2), repeat=2), repeat=2):
        residual = Counter()
        for xy in product(range(3), repeat=2):
            residual[max(sum(u == v for u, v in zip(xy, role)) for role in (a, b))] += 1
        require(residual[1] + residual[2] <= 8, "one residual match")
        require(residual[2] <= ((-1 not in a) + (-1 not in b)), "two residual matches")
        tests += 1
    return tests


def audit():
    require(coverage() == comb(17, 7), "covered column multisets")
    require([len(list(four.special_columns(k))) for k in (1, 2, 3)] == [19, 49, 10],
            "special column profiles")
    print(f"four-state masks  {masks()} exact, {address_masks()} address pairs, {split_masks()} low-score")
    print(f"four-state cover  {comb(17, 7):,} multisets, {overlap()} residual pairs")
    four.audit()


if __name__ == "__main__":
    audit()
