"""Check the dual bound, support size, rounding guarantee and three finite choice sets."""

import json
from csv import DictReader
from fractions import Fraction as F
from hashlib import sha256
from itertools import (
    combinations,
    combinations_with_replacement,
    pairwise,
    permutations,
)
from math import gcd, lcm, prod
from pathlib import Path

HERE = Path(__file__).resolve().parent
GAME = HERE.parent.parent / "crj-price-game-01"
PIN = "10ed16543bcfc4da6a8797ca79770968aae9a30e62645fbaa2122751d1184eab"


def require(ok, problem):
    if not ok:
        raise ValueError(problem)


def rows(name):
    with (HERE / name).open(encoding="ascii", newline="") as f:
        return list(DictReader(f, delimiter="\t"))


def games(folder=GAME, dense=False):
    data = (folder / "evidence.jsonl").read_bytes()
    require(sha256(data).hexdigest() == PIN, "changed public ledger")
    for line in data.splitlines():
        yield Game(json.loads(line), dense)


def dot(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


def fee(hist, k):
    return sum(min(k, t) * n for t, n in hist)


def expand(hist, width):
    """Full cost expansion used by the optional search."""
    return project(hist, range(1, width + 1))


def project(hist, widths):
    """Integrate integer slopes on a grid containing every change in slope."""
    slope = sum(n for _, n in hist)
    declines = dict(hist)
    amount = previous = 0
    for k in widths:
        amount += slope * (k - previous)
        yield amount
        slope -= declines.get(k, 0)
        previous = k
    require(slope == 0 and amount == fee(hist, previous), "missing breakpoint")


def envelope(known):
    """Lowest possible prefix sums of nonincreasing integral slopes."""
    lo, left = 0, 0
    last = None
    for hi, right in sorted(known.items()):
        a, s = divmod(right - left, hi - lo)
        require(a >= 0 and (last is None or a + int(s > 0) <= last), "nonconcave minima")
        for i in range(1, hi - lo + 1):
            yield left + i * a + min(i, s)
        last, lo, left = a, hi, right


def impossible_to_beat(m, target, constraints, d):
    """Eliminate two counts analytically. If d=3, fix the first count in turn."""
    for fixed in range(m + 1) if d == 3 else (0,):
        remaining = m - fixed
        left, right = 0, remaining if d >= 2 else 0
        for costs, b in constraints:
            limit = (target.numerator * m * b - 1) // target.denominator
            room = limit - fixed * costs[0] - remaining * costs[-1]
            slope = costs[-2] - costs[-1] if d >= 2 else 0
            if slope > 0:
                right = min(right, room // slope)
            elif slope < 0:
                left = max(left, -(room // -slope))
            elif room < 0:
                right = -1
            if left > right:
                break
        if left <= right:
            return False
    return True


def primitive_exclusion(target, weights, floors, cost):
    """Recheck the integer direction obstruction for both three-plan records."""
    q = lcm(*(v.denominator for v in target))
    p = [int(q * v) for v in target]
    excess = cost - dot(weights, floors)
    limits = [excess // w for w in weights]
    require(gcd(q, p[0]) == 1 and max(limits) * 2 < q, "direction assumptions")
    residues = [x * pow(p[0], -1, q) % q for x in p]
    for s in range(1, limits[0] + 1):
        h = [(s * r + q // 2) % q - q // 2 for r in residues]
        require(
            any(abs(x) > b for x, b in zip(h, limits, strict=True)) or dot(h, weights) != 0,
            "possible pair",
        )
    return limits[0]


def nonsingular(matrix):
    n = len(matrix)
    det = 0
    for p in permutations(range(n)):
        inversions = sum(p[i] > p[j] for i, j in combinations(range(n), 2))
        det += (-1) ** inversions * prod(matrix[i][p[i]] for i in range(n))
    return det != 0


def tickets(row, m, size):
    data = [tuple(map(int, item.split("*"))) for item in row["cuts_zero_based"].split(",")]
    require(
        all(0 <= j < size and n > 0 for j, n in data) and sum(n for j, n in data) == m,
        "invalid allocation",
    )
    require(len(dict(data)) == len(data), "duplicate cut")
    return dict(data)


def decimal12(x):
    integer, frac = divmod(round(x * 10**12), 10**12)
    return f"{integer}.{frac:012d}"


class Game:
    """The checker trusts the archived price minima, never the finite search."""

    def __init__(self, record, dense):
        self.key = record["id"], record["model"]
        self.r = record["roots"]
        self.hist = [cut["curve"] for cut in record["cuts"]]
        self.visible = tuple(i for i, h in enumerate(self.hist) if self.hist.index(h) == i)
        self.prices, self.known = {}, {}
        for cut in record["cuts"]:
            direction = tuple(map(tuple, cut["weights"]))
            terminal = cut["steps"][-1]
            require(terminal["pending"] == 0 and direction not in self.prices, "cut termination")
            price = terminal["lower"]
            self.prices[direction] = price
            if len(direction) == 1:
                ((k, w),) = direction
                require(w == 1, "unexpected single price")
                self.known[k] = price
        self.lower = list(envelope(self.known))
        require(
            len(self.lower) == self.r
            and self.known[1] == record["items"]
            and self.known[self.r] == record["events"],
            "wrong endpoints",
        )
        self.saturation = min(k for k in self.known if self.known[k] == self.known[self.r])
        widths = (
            range(1, self.r + 1)
            if dense
            else sorted(self.known.keys() | {k for h in self.hist for k, _ in h})
        )
        columns = (project(h, widths) for h in self.hist)
        self.costs = dict(zip(widths, zip(*columns, strict=True), strict=True))
        for j, (direction, v) in enumerate(self.prices.items()):
            charges = [sum(w * self.costs[k][i] for k, w in direction) for i in range(len(self.hist))]
            require(charges[j] == v == min(charges), "price contradicts a public plan")
        self._dual(record["concave"])

    def _dual(self, cert):
        self.dual = tuple(map(tuple, cert["dual"]))
        self.axes, self.w = zip(*self.dual, strict=True)
        self.b = tuple(self.known[k] for k in self.axes)
        self.d = self.prices[self.dual]
        self.v = F(self.d, dot(self.b, self.w))
        self.q = lcm(*((self.v * b).denominator for b in self.b))
        self.support = tuple(self.hist.index(h) for h, p in cert["support"])
        self.prob = tuple(F(p) for h, p in cert["support"])
        self.N = lcm(*(p.denominator for p in self.prob))
        self.masses = tuple(int(self.N * p) for p in self.prob)
        self.active = {j: tuple(self.costs[k][j] for k in self.axes) for j in self.visible}
        tied = {j for j, col in self.active.items() if dot(col, self.w) == self.d}
        require(tied == set(self.support), "unexpected visible tight histogram")
        n = len(self.support)
        require(
            self.v == F(cert["value"]) and min(self.prob) > 0 and sum(self.prob) == 1,
            "dual or probability",
        )
        require(n == len(self.axes) and 1 <= n <= 3 and self.N % self.q == 0, "support shape")
        matrix = list(zip(*(self.active[j] for j in self.support), strict=True))
        self.dual_rows = list(zip(matrix, self.b, strict=True))
        require(all(dot(row, self.prob) == self.v * b for row, b in self.dual_rows), "loose axis")
        require(nonsingular(matrix), "dependent support columns")
        self.upper(dict(zip(self.support, self.masses, strict=True)), self.v)
        self.directions = 0
        if n == 3:
            self.directions = primitive_exclusion(
                [self.v * b for b in self.b], self.w, self.b, self.d
            )
        if n >= 2:
            require(self.q > 1, "integrality does not exclude one")
        self.half, self.order = min((self._variation(p), p) for p in permutations(range(n)))

    def _variation(self, order):
        js = [self.support[j] for j in order]
        return max(
            F(sum(abs(row[a] - row[b]) for a, b in pairwise(js)), 2 * self.lower[k - 1])
            for k, row in self.costs.items()
        )

    def upper(self, counts, target, cap=None, first=False):
        """Require all widths to fit and a directly priced width to attain the ratio."""
        total = sum(counts.values()) * target
        if cap is not None:
            require(
                cap in self.costs and (cap in self.known or cap >= self.saturation), "uncertified cap"
            )
        hit = False
        for k, costs in self.costs.items():
            room = total.numerator * self.lower[k - 1] - total.denominator * sum(
                n * costs[j] for j, n in counts.items()
            )
            require(room >= 0 and (k != cap or room == 0), "invalid all-width upper")
            if room == 0:
                require(not first or cap <= k, "earlier tie")
                hit |= k in self.known
        require(hit, "no direct cap attains upper")

    def summary(self, row):
        require((row["batch"], row["model"]) == self.key, "summary case")
        reported = (
            F(row["value"]),
            int(row["necessary_multiple"]),
            int(row["ticket_witness"]),
            F(row["variation_half"]),
            tuple(int(i) - 1 for i in row["order"].split(",")),
        )
        require(reported == (self.v, self.q, self.N, self.half, self.order), "summary precision")

    def _floor(self, floor, m):
        # Check both sides of the first discontinuity passing the weighted floor test.
        a, b = floor.numerator, floor.denominator
        for eps in (0, 1):
            totals = [(a * m * x - eps) // b for x in self.b]
            require((dot(totals, self.w) >= m * self.d) == (eps == 0), "price floor not first")
        for weights, optimum in self.prices.items():
            lhs = sum(w * ((a * m * self.known[k]) // b) for k, w in weights)
            require(lhs >= m * optimum, "another published price strengthens lower")
        require((floor == self.v) == (m % self.q == 0), "wrong multiple condition")

    def _round(self, m):
        cuts = [0]
        cumulative = 0
        for j in self.order:
            cumulative += self.masses[j] * m
            cuts.append((2 * cumulative + self.N) // (2 * self.N))
        return {self.support[j]: cuts[i + 1] - cuts[i] for i, j in enumerate(self.order)}

    def budget(self, row, m):
        require((row["batch"], row["model"], int(row["M"])) == (*self.key, m), "budget case")
        floor, sub, upper, rounded = (
            F(row[k]) for k in ("integer_floor", "restricted_lower", "witness_upper", "rounded_upper")
        )
        self._floor(floor, m)
        fixed = tuple(map(int, row["allocation"].split(",")))
        require(
            sum(fixed) == m and min(fixed) >= 0 and len(fixed) == len(self.support),
            "malformed allocation",
        )
        require(self.v <= floor <= sub == upper <= rounded <= self.v + self.half / m, "ordering")
        require(impossible_to_beat(m, sub, self.dual_rows, len(fixed)), "unproved restricted lower")
        require(row["excess"] == decimal12(upper - self.v), "excess rounding")
        cap = int(row["cap"])
        require(int(row["known"]) == int(cap in self.known), "cap flag")
        self.upper(dict(zip(self.support, fixed, strict=True)), upper, cap, first=True)
        require(any(dot(costs, fixed) == upper * m * b for costs, b in self.dual_rows), "no dual tie")
        self.upper(self._round(m), rounded)
        return floor, upper, rounded

    def pair(self, row, m, restricted):
        q = F(row["pair_upper"])
        require(q == F(row["visible_pair_lb"]), "unclosed pair result")
        counts = tickets(row, m, len(self.hist))
        cap = int(row["direct_cap"])
        require(len(counts) <= 2 and cap in self.known, "pair or cap")
        self.upper(counts, q, cap)
        for x, y in combinations_with_replacement(self.active.values(), 2):
            constraints = list(zip(zip(x, y, strict=True), self.b, strict=True))
            require(impossible_to_beat(m, q, constraints, 2), "visible pair lower")
        require(
            F(row["improvement"]) == restricted - q
            and int(row["beats_restricted"]) == int(q < restricted),
            "pair comparison",
        )
        return q
