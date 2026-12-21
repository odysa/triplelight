"""Independent integer enumeration of layouts, donor supersets and cut positions on tiny inputs."""

from functools import partial
from itertools import product
from random import Random

from demand_model import Limits, Problem, require
from demand_solver import bounded, unrestricted


def subsets(values):
    items = list(values)
    for bits in range(1 << len(items)):
        yield frozenset(k for bit, k in enumerate(items) if bits & (1 << bit))


def read_prices(case):
    costs = {}
    for paid in subsets(range(len(case.lengths))):
        starts = sum(d - 1 not in paid for d in paid)
        costs[paid] = sum(case.lengths[d] for d in paid) + starts * case.limits.call
    return costs


def partitions(active):
    for split in subsets(range(1, len(active))):
        begin = 0
        runs = []
        for end in sorted(split) + [len(active)]:
            runs.append(active[begin:end])
            begin = end
        yield runs


def batch(case, active, reuse, cuts=()):
    best = None
    for groups in partitions(active):
        charge = 0
        previous = None
        for ranks in groups:
            if (len(ranks) > case.limits.group or any(j != i + 1 or j not in case.links or j in cuts
                                                     for i, j in zip(ranks, ranks[1:]))):
                break
            donors = {d for i in ranks for d in case.offers[i]}
            first = ranks[0]
            if reuse and previous == first - 1 and first in case.links:
                donors -= set(case.offers[previous])
            previous = ranks[-1]
            size = sum(case.lengths[i] for i in donors)
            if size > case.limits.bytes:
                break
            charge += size + case.limits.call
        else:
            best = charge if best is None else min(best, charge)
    require(best is not None, "no service")
    return best


def enumerate_layouts(case):
    require(len(case.offers) <= 8 and len(case.lengths) <= 9, "enumeration limit")
    possible = read_prices(case)
    records = {}
    for selected in subsets(case.offers):
        stored = [22 if i in selected else length for i, length in enumerate(case.local)]
        relaxed = 1000 * sum(stored)
        legal = [relaxed, relaxed]
        for ranks, weight in case.queries:
            primary = sum(stored[i] for i in ranks)
            active = [i for i in ranks if i in selected]
            needs = {d for i in active for d in case.offers[i]}
            read = min(cost for paid, cost in possible.items() if needs <= paid)
            relaxed += weight * (primary + read)
            for reuse in (False, True):
                legal[reuse] += weight * (primary + (batch(case, active, reuse) if active else 0))
        records[selected] = relaxed, *legal
    return records


def check(case):
    values = enumerate_layouts(case)
    cheap = unrestricted(case)[0]
    require(values[cheap][0] == min(cost[0] for cost in values.values()), "relaxed optimum differs")
    require(all(a <= c <= b for a, b, c in values.values()), "invalid service relation")
    empty = values[frozenset()][0]
    for choice, (relaxed, _, _) in values.items():
        require(empty - relaxed == case.evaluate(choice, case.uncapped_charge)["gain"], "relaxed price")
    for reuse in (False, True):
        price = 1 + reuse
        actual = bounded(case, reuse, verify=True)
        require(values[actual][price] == min(cost[price] for cost in values.values()), "capped optimum differs")
        for choice, cost in values.items():
            best = case.evaluate(choice, partial(case.batch_charge, reuse=reuse))["gain"]
            greedy = case.evaluate(choice, partial(case.greedy_charge, reuse=reuse))["gain"]
            require(empty - cost[price] == best and best >= greedy and (not reuse or best == greedy),
                    "capped service price")
    return len(values)


def small():
    offers = {0: (0, 1), 1: (1, 2), 2: (2, 3)}
    for lengths, links, call, cap, active in product(product([40, 60], repeat=3), subsets([1, 2]),
                                                     [0, 8, 64], [1, 2, 3], subsets(range(3))):
        demand = [(range(3), 1000)]
        if active:
            demand.append((sorted(active), 300))
        yield Problem(lengths, [31, 42, 36, 49], offers, links, demand, Limits(call, cap, 140))


def irregular(seed=20261221, trials=256):
    rand = Random(seed)
    for _ in range(trials):
        n = rand.randint(2, 6)
        local = [rand.randint(27, 110) for _ in range(n)]
        sizes = [rand.randint(12, 70) for _ in range(n + 2)]
        offers = {}
        for i in range(n):
            option = rand.randrange(5)
            if option == 1:
                offers[i] = (i,)
            elif option > 1:
                offers[i] = (i, i + 1)
        links = {i for i in range(1, n) if all(len(offers.get(j, ())) == 2 for j in (i - 1, i))
                 and rand.randrange(2)}
        queries = []
        for _ in range(rand.randrange(5)):
            ranks = sorted({rand.randrange(n) for _ in range(rand.randint(1, n))})
            queries.append((ranks, rand.choice([0, 20, 100, 500, 1000, 2000])))
        yield Problem(local, sizes, offers, links, queries,
                      Limits(rand.randrange(128), rand.randint(1, 5), rand.randint(140, 270)))


def overlap(seed=81173, trials=160):
    """Every case has at least two intersecting proper subspans and a full demand."""
    rand = Random(seed)
    for _ in range(trials):
        n = rand.randint(3, 6)
        local = [rand.randint(27, 130) for _ in range(n)]
        sizes = [rand.randint(12, 70) for _ in range(n + 1)]
        offers = {i: (i, i + 1) for i in range(n)}
        requests = [(range(0, n), 10), (range(0, n - 1), 500), (range(1, n), 230)]
        for _ in range(3):
            start = rand.randrange(n)
            requests.append((range(start, rand.randrange(start + 1, n + 1)), rand.randrange(2000)))
        yield Problem(local, sizes, offers, range(1, n), requests,
                      Limits(rand.randrange(128), rand.randint(1, 5), rand.randint(140, 240)))


if __name__ == "__main__":
    for generator in (small, irregular, overlap):
        checked = [check(case) for case in generator()]
        print(generator.__name__, "cases", len(checked), "layouts", sum(checked))
