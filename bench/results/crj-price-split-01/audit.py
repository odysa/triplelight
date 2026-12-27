"""Reconstruct the price games and verify rational witnesses independently."""

from collections import Counter
from fractions import Fraction
from itertools import product
import json
import sys


def require(ok):
    if not ok:
        raise ValueError("invalid game certificate")


def reverse_first(clauses, keys, n):
    """Enumerate reverse breakpoints, then the least sufficient forward side."""
    options = {r: {0} for r in keys if r >= n}
    for c in clauses:
        s, t, x, y = (c[k] for k in ("s", "t", "x", "y"))
        require(s < n <= t and 1 <= x <= len(keys[s]) and 1 <= y <= len(keys[t]))
        options[t].add(y)
    for choice in product(*options.values()):
        plan = dict.fromkeys(keys, 0)
        plan.update(zip(options, choice))
        for c in clauses:
            if plan[c["t"]] < c["y"]:
                s = c["s"]
                plan[s] = max(c["x"], plan[s])
        yield plan


def pay(uses, price):
    return sum(min(k, price.get(v, 1)) for v, k in uses.items())


def prove(obj):
    keys = dict(obj["keys"])
    clauses = obj["clauses"]
    m = obj["m"]

    def copies(plan):
        require(all(plan[c["s"]] >= c["x"] or plan[c["t"]] >= c["y"] for c in clauses))
        require(plan.keys() == keys.keys() and all(0 <= k <= len(keys[r]) for r, k in plan.items()))
        return Counter(v for r, end in plan.items() for v in keys[r][:end])

    plans = [copies(plan) for plan in reverse_first(clauses, keys, obj["n"])]
    # The two prunings can preserve different dominated plans. Include any
    # additional repeated positions present in the returned threshold mixture.
    policy = [(copies(dict(w["plan"])), int(w["mass"])) for w in obj["policy"]]
    total = sum(w for _, w in policy)
    require(total > 0 and all(w > 0 for _, w in policy))
    value = Fraction(int(obj["units"]), int(obj["value"]))
    require(value >= 1)

    # A mixed price certificate lower bounds every pure plan and hence
    # every lottery. Independent pricing is fixed before the random draw.
    dual = [(w["price"], Fraction(int(w["weight"]), int(obj["units"]))) for w in obj["sparse"]]
    tight = 0
    inventory = set(v for chain in keys.values() for v in chain)
    for tariff, y in dual:
        require(y > 0 and tariff.keys() <= inventory and all(1 <= v <= m for v in tariff.values()))
        tight += y * min(pay(p, tariff) for p in plans)
    require(tight * value == 1)
    require(all(sum(y * pay(p, tariff) for tariff, y in dual) >= 1 for p in plans))

    # Enumerate all caps including the interior. Every payoff ratio uses its
    # own best comparator. No LP or optimization library is involved.
    sizes = Counter()
    for counts in plans + [z for z, _ in policy]:
        sizes |= counts
    d = {key: range(1, min(m, k) + 1) for key, k in sizes.items() if k > 1}
    worst = Fraction()
    tested = 0
    for chosen in product(*d.values()):
        price = dict(zip(d, chosen))
        target = min(pay(p, price) for p in plans)
        require(target > 0)
        actual = sum(w * pay(p, price) for p, w in policy)
        worst = max(worst, Fraction(actual, total * target))
        tested += 1
    require(worst == value)
    return tested


def centers(n, size):
    """Verify a nonuniform support using every column of the ordered family."""
    d = 18 * n + 9
    gamma = Fraction(484 * n + 241, 428 * n + 698)
    a = 2 * gamma - 1
    c = [min(2 * round(Fraction(i * n, 2 * (size - 2))), n // 2 * 2)
         for i in range(size - 1)]
    require(c == sorted(set(c)))
    pressure = [Fraction(1, d)] * (n + 1)
    pressure[0] += Fraction(1, 2)
    pressure[n] = Fraction(1, 2) - Fraction(n, d)
    bills = [n * (6 * n + 11) + n * (n + 1) + 2 * j * (j + 1)
             for j in range(n + 1)]
    u = [min((j - p) ** 2 for p in c) for j in range(n + 1)]
    h = sum(x * w for x, w in zip(u, pressure))
    g = sum(x * w for x, w in zip(bills, pressure))
    delta = a * h / (g - 2 * h)
    b = a + 2 * delta
    policy = {0: Fraction(1, 2) + b / (2 * d),
              n: Fraction(1, 2) - b * (2 * c[-1] + 1) / (2 * d)}
    for first, last in zip(c, c[1:]):
        policy[(first + last) // 2] = b * (last - first) / d
    require(len(policy) == size and min(policy.values()) > 0 and sum(policy.values()) == 1)
    for j in range(n + 1):
        regret = sum(p * (d * abs(k - j) + j * (j + 1) - k * (k + 1))
                     for k, p in policy.items())
        require((gamma + delta) * bills[j] - regret == b * u[j])


def main():
    for n in (31, 64, 127, 512, 1503):
        for size in (3, 5, 8, 11):
            centers(n, size)
    controls = [prove(json.loads(row)) for row in sys.stdin]
    require(len(controls) == 490)
    print(f"Verified {len(controls)} rational games over {sum(controls)} assignments")


if __name__ == "__main__":
    main()
