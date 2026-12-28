"""Exact tiny cache-state search. Uses only synthetic masks and integer prices."""

import json
from dataclasses import dataclass
from itertools import product


def check(ok, *context):
    if not ok:
        raise AssertionError(context)


def subsets(mask):
    while mask:
        yield mask
        mask = (mask - 1) & mask
    yield 0


def service(h, w):
    """Buy arbitrary subsets of all rows and columns, then pay residual directs."""
    offers = []
    for r in range(h):
        offers.append((((1 << w) - 1) << (r * w), w + 1))
    for c in range(w):
        offers.append((sum(1 << (r * w + c) for r in range(h)), h + 1))
    plans = [(0, 0)]
    for cells, price in offers:
        plans += [(old | cells, cost + price) for old, cost in plans]
    return tuple(
        min(cost + 2 * (mask & ~cover).bit_count() for cover, cost in plans)
        for mask in range(1 << (h * w))
    )


@dataclass
class Edition:
    demand: tuple
    first: tuple
    active: int
    repeated: int
    once: int
    transition: dict
    reset: int
    seeded: int


class Tiny:
    def __init__(self, h, w, k):
        self.h, self.w, self.k = h, w, k
        self.universe = (1 << (h * w)) - 1
        self.domain = range(self.universe + 1)
        self.states = tuple(s for s in self.domain if s.bit_count() <= k)
        self.rent = service(h, w)
        self.tables = {}

    def edition(self, demand):
        """Exact cost for every pair of entering and leaving caches, excluding fees."""
        if demand in self.tables:
            return self.tables[demand]
        active = repeated = 0
        first = []
        for mask in demand:
            first.append(mask & ~active)
            repeated |= mask & active
            active |= mask
        transitions = {}
        for start in self.states:
            # Free evictions are allowed, even with no batches at all.
            dp = {s: 0 for s in subsets(start)}
            for mask in demand:
                new = {}
                for old, cost in dp.items():
                    service_cost = cost + self.rent[mask & ~old]
                    for after in self.states:
                        if after & ~(old | mask):
                            continue
                        candidate = service_cost + (after & ~old).bit_count()
                        if after not in new or candidate < new[after]:
                            new[after] = candidate
                dp = new
            transitions[start] = dp
        c = transitions[0][0]
        seeded = min(s.bit_count() + transitions[s][0] for s in self.states)
        n = active.bit_count()
        length = max(self.h, self.w)
        extra = (max(0, n - self.k) + length - 1) // length
        lower = max(
            (c + 2) // 3, c - 2 * self.k, n + extra, sum(self.rent[f] for f in first) - self.k
        )
        check(c >= seeded >= lower, "edition lower bounds", demand)
        out = Edition(
            demand, tuple(first), active, repeated, active ^ repeated, transitions, c, seeded
        )
        self.tables[demand] = out
        return out

    def solve(self, editions, dirty):
        """Return a globally cheapest schedule, with deterministic cut tie-breaking."""
        check(len(editions) == len(dirty) + 1)
        paths = {0: (0, ())}
        for e, reject in zip(editions[:-1], dirty, strict=True):
            new = {}
            for start, (cost, cuts) in paths.items():
                for out, local in e.transition[start].items():
                    if out & reject:
                        continue
                    candidate = (cost + local + out.bit_count(), cuts + (out,))
                    if out not in new or candidate < new[out]:
                        new[out] = candidate
            paths = new
        return min(
            (cost + editions[-1].transition[s][0], cuts) for s, (cost, cuts) in paths.items()
        )

    def local_check(self, e):
        """Check the strengthened erasure inequality for every feasible endpoint pair."""
        pairs = 0
        for start, table in e.transition.items():
            service_cost = sum(self.rent[start & mask] for mask in e.first)
            restarts = (start & e.repeated).bit_count()
            for out, cost in table.items():
                starts = (out & e.once & ~start).bit_count()
                check(
                    e.reset <= cost + service_cost + restarts - starts,
                    "local",
                    e.demand,
                    start,
                    out,
                )
                pairs += 1
        return pairs

    def validate(self, editions, dirty):
        m = len(editions)
        c = editions[0].reset
        reset = sum(e.reset for e in editions)
        opt, cuts = self.solve(editions, dirty)
        b = sum(x.bit_count() for x in cuts)
        d = max((x.bit_count() for x in cuts), default=0)
        gap = reset - opt
        args = tuple(e.demand for e in editions), dirty, cuts, reset, opt
        check(0 <= gap <= 2 * b <= 2 * (m - 1) * self.k, "additive", args)
        check(opt >= c + b, "first", args)
        check(opt >= c + sum(e.seeded for e in editions[1:]), "seeded", args)
        bound = (m + 1) * self.k + 1
        check(gap * bound <= 2 * (m - 1) * self.k * opt, "heterogeneous ratio", args)
        n = 0
        for e in editions:
            n |= e.active
        n = n.bit_count()
        limit = max(self.h, self.w)
        check(opt >= b + d + n + (n + limit - 1) // limit, "startup", args)
        check(3 * opt >= reset + 2 * c, "first ratio", args)
        if m == 2:
            x, y = editions
            allowed = x.active & y.active & (x.repeated | y.repeated) & ~dirty[0]
            reduced = min(
                x.transition[0][s] + s.bit_count() + y.transition[s][0]
                for s in self.states
                if not s & ~allowed
            )
            check(reduced == opt, "single-use crossing pruning", args)
            both = (x.repeated & y.repeated & allowed).bit_count()
            any_repeat = allowed.bit_count()
            check(
                gap <= min(self.k, both) + min(self.k, any_repeat),
                "two-edition asymmetric repeats",
                args,
            )
        same = all(e is editions[0] for e in editions)
        if same and m > 1:
            t = editions[0]
            check(3 * opt >= (m + 2) * c, "identical ratio", args)
            r = t.repeated.bit_count()
            a = min(r, self.k)
            q = min(t.once.bit_count(), self.k - a)
            check(gap <= 2 * (m - 1) * a + (m - 2) * q, "mixed additive", args)
            check(2 * opt >= (m + 2) * (c - a), "mixed ratio", args)
            br = sum((x & t.repeated).bit_count() for x in cuts)
            starts = sum(
                (x & t.once & ~prev).bit_count()
                for prev, x in zip((0,) + cuts[:-1], cuts, strict=True)
            )
            check(opt >= c + b + starts and gap <= b + br - starts, "chain", args)
            check(starts * (m - 1) >= b - br, "run length", args)
            check(2 * (m - 1) * opt >= (m + 2) * ((m - 1) * c - br), "mixed unrounded", args)
            coverage = occupied = spare = 0
            for reject in dirty:
                allowed = t.repeated & ~reject
                value = min(2 * self.k, sum(self.rent[f & allowed] for f in t.first))
                slots = (value + 1) // 2
                coverage += value
                occupied += slots
                spare += min((t.once & ~reject).bit_count(), self.k - slots)
            check((m - 1) * (gap - coverage) <= (m - 2) * spare, "shared additive", args)
            check(
                2 * (m - 1) * opt >= (m - 1) * (m + 2) * c - m * coverage + (m - 2) * occupied,
                "shared mixed",
                args,
            )
            check(2 * opt >= (m + 1) * c - coverage + occupied, "shared intermediate", args)
            if n:
                check(c > a, "positive denominator", args)
            if opt and 3 * opt == (m + 2) * c:
                check(
                    n <= self.k and c == 3 * n and not any(t.active & x for x in dirty),
                    "necessary equality conditions",
                    args,
                )
            if n <= self.k and c == 3 * n and not any(t.active & x for x in dirty):
                check(3 * opt == (m + 2) * c, "sufficient equality conditions", args)
        return reset, opt, cuts


def words(nonempty, length):
    for count in range(length + 1):
        yield from product(nonempty, repeat=count)


def suite(h, w, k, length, patterns):
    machine = Tiny(h, w, k)
    episodes = [machine.edition(t) for t in words(range(1, 1 << (h * w)), length)]
    result = dict(
        h=h,
        w=w,
        k=k,
        batch_limit=length,
        editions=len(episodes),
        endpoint_pairs=sum(map(machine.local_check, episodes)),
        checks=[],
    )
    for m, identical in patterns:
        cases = positive = improving = perturbations = 0
        traces = ((e,) * m for e in episodes) if identical else product(episodes, repeat=m)
        for trace in traces:
            costs = {}
            for dirty in product(machine.domain, repeat=m - 1):
                r, o, _ = machine.validate(trace, dirty)
                cases += 1
                positive += o > 0
                improving += r > o
                costs[dirty] = o
            for dirty, value in costs.items():
                for i, reject in enumerate(dirty):
                    for j in range(h * w):
                        if reject & (1 << j):
                            continue
                        stricter = dirty[:i] + (reject | (1 << j),) + dirty[i + 1 :]
                        check(0 <= costs[stricter] - value <= 2, "one dirty bit", dirty, i, j)
                        perturbations += 1
        result["checks"].append(
            dict(
                m=m,
                order="same" if identical else "arbitrary",
                cases=cases,
                positive=positive,
                improving=improving,
                perturbations=perturbations,
            )
        )
    return result


def examples():
    tests = [
        ("identical equality", 1, 2, 2, [(1, 1, 2, 2)] * 2, [0], 12, 8),
        ("identical long", 1, 2, 2, [(1, 1, 2, 2)] * 6, [0] * 5, 36, 16),
        ("different equality", 1, 2, 2, [(3, 3), (1, 1, 2, 2)], [0], 11, 7),
        ("singleton tie", 1, 1, 1, [(1,)] * 2, [0], 4, 4),
        ("singleton equality", 1, 2, 2, [(1, 2)] * 4, [0] * 3, 16, 12),
        ("mixed equality", 1, 2, 2, [(1, 1, 2)] * 3, [0, 0], 15, 10),
        ("gap across empty edition", 1, 1, 1, [(1, 1), (), (1, 1)], [0, 0], 6, 5),
        ("dirty", 1, 1, 1, [(1, 1)] * 3, [1, 0], 9, 7),
        ("shared row", 1, 2, 2, [(3, 3)] * 2, [0], 10, 7),
        ("row and column offers", 2, 2, 4, [(15, 15)] * 2, [0], 20, 14),
        ("capacity zero", 1, 1, 0, [(1, 1)] * 2, [0], 8, 8),
        ("empty", 1, 1, 1, [(), (0,), ()], [0, 0], 0, 0),
    ]
    result = []
    for name, h, w, k, demand, dirty, reset, optimum in tests:
        machine = Tiny(h, w, k)
        trace = tuple(machine.edition(d) for d in demand)
        r, o, cuts = machine.validate(trace, dirty)
        check((r, o) == (reset, optimum), name, (r, o), cuts)
        result.append(
            dict(
                name=name,
                h=h,
                w=w,
                k=k,
                editions=demand,
                dirty=dirty,
                reset=r,
                optimum=o,
                cuts=cuts,
                gap=r - o,
            )
        )
    return result


def main():
    parts = [suite(1, 2, k, 2, [(1, False), (2, False), (3, False)]) for k in range(3)]
    parts += [suite(2, 1, k, 3, [(2, True), (3, True), (4, True)]) for k in range(3)]
    parts += [suite(2, 2, k, 2, [(2, True)]) for k in range(5)]
    outputs = examples()
    print(
        json.dumps(
            dict(
                suites=parts,
                examples=outputs,
                total_cases=sum(row["cases"] for p in parts for row in p["checks"]),
                total_perturbations=sum(r["perturbations"] for p in parts for r in p["checks"]),
                local_pairs=sum(p["endpoint_pairs"] for p in parts),
            ),
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
