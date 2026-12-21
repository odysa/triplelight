"""Independent subset, donor-superset and partition checks for small directional permutations."""

from collections import Counter
from itertools import permutations, product
from random import Random
from types import SimpleNamespace

from duplex_inputs import check_pair, require
from duplex_adjacent import solve
from duplex_cut import Network, credits, optimize, scan
from duplex_paths import paths
from duplex_profiles import inverse, links, offsets
from demand_exhaust import batch, subsets
from demand_model import Limits, Problem


def geometry(order, block):
    starts = tuple(dict(offsets(stream, block)) for stream in (order, inverse(order)))
    offers = check_pair(starts, len(order), block)
    seams = tuple(set(links(mapping, len(order), block)) for mapping in starts)
    return offers, seams


def path_audit(maximum=8):
    result = Counter()
    for n in range(1, maximum + 1):
        for order in permutations(range(n)):
            for block in (2, 3, 4):
                offers, edges = geometry(order, block)
                pair = tuple(SimpleNamespace(offers=candidates, links=links)
                             for candidates, links in zip(offers, edges, strict=True))
                rebuilt = {v for path in paths(pair) for v in path if v[1] in offers[v[0]]}
                require(rebuilt == {(r, i) for r, side in enumerate(offers) for i in side}, "omitted vertex")
                result["geometries"] += 1
                result["offers"] += len(rebuilt)
                result["seams"] += sum(map(len, edges))
    return result


def fixed(case, selected, opposite):
    """All gain terms from one role. Compute each donor service without the cut or placement DP."""
    stored = [22 if i in selected else width for i, width in enumerate(case.local)]
    saving = 1000 * (sum(case.local) - sum(stored))
    gains = {k: saving for k in ("typed", "raw", "independent", "carry", "fresh")}
    for ranks, weight in case.queries:
        active = [i for i in ranks if i in selected]
        if not active:
            continue
        gains_primary = sum(case.local[i] - stored[i] for i in active)
        must = {d for i in active for d in case.offers[i]}
        prices = {}
        for paid in subsets(range(len(case.lengths))):
            if not must <= paid:
                continue
            size = sum(22 if d in opposite else case.lengths[d] for d in paid)
            cost = size + case.limits.call * sum(d - 1 not in paid for d in paid)
            prices["raw"] = min(cost, prices.get("raw", cost))
            if not paid & opposite:
                prices["typed"] = min(cost, prices.get("typed", cost))
        prices["independent"] = sum(case.limits.call + sum(case.lengths[j] for j in case.offers[i]) for i in active)
        prices["carry"] = batch(case, active, True)
        prices["fresh"] = batch(case, active, False)
        for key, cost in prices.items():
            gains[key] += weight * (gains_primary - cost)
    return gains


def enumerate_layouts(pair):
    require(sum(len(c.offers) for c in pair) <= 11, "tiny layout budget exceeded")
    plans = {}
    for a, b in product(*(subsets(c.offers) for c in pair)):
        if any(j in b for i in a for j in pair[0].offers[i]) or any(i in a for j in b for i in pair[1].offers[j]):
            continue
        left, right = fixed(pair[0], a, b), fixed(pair[1], b, a)
        plans[a, b] = {k: left[k] + right[k] for k in left}
    return plans


def check(case):
    plans = enumerate_layouts(case)
    for chosen, prices in plans.items():
        require(prices["raw"] >= prices["typed"] >= prices["carry"] >= prices["fresh"] >= prices["independent"],
                "inconsistent donor services")
        for mode in ("typed", "raw"):
            require(prices[mode] == scan(case, chosen, mode)[0], "direct read price differs")
    typed, initial, selected, audit = optimize(case, 4095)
    _, disputes = scan(case, initial.chosen, "floor")
    for covered in (set(disputes), {(r, i) for r, side in enumerate(case) for i in side.offers}):
        rebates = credits(case, covered)
        result, _ = Network(case, rebates).solve("floor", {})
        for choice, prices in plans.items():
            adjusted = scan(case, choice, "floor", allowances=rebates)[0]
            require(prices["raw"] <= adjusted <= result.gain, "invalid rebate allowance")
    answers = dict(typed=typed.chosen, raw=selected)
    require(audit["gap"] == 0, "incomplete tiny search")
    for key, reuse in (("independent", None), ("fresh", False), ("carry", True)):
        choices, value = solve(case, reuse)
        if reuse is not None:
            require(value == solve(case, reuse, general=True)[1], "general interval DP")
        answers[key] = choices
    for mode, answer in answers.items():
        require(plans[answer][mode] == max(row[mode] for row in plans.values()), "optimum differs")
    return len(plans)


def problem(order, block, rng):
    offers, seams = geometry(order, block)
    n = (len(order) + block - 1) // block
    widths = [[rng.randint(27, 140) for _ in range(n)] for _ in range(2)]
    limits = Limits(rng.choice((0, 32, 64, 128)), rng.randint(1, 4), rng.randint(280, 350))
    pair = []
    for role in (0, 1):
        requests = []
        for _ in range(rng.randint(0, 5)):
            ranks = sorted({rng.randrange(n) for _ in range(rng.randint(1, n))})
            requests.append((ranks, rng.choice((100, 500, 1000, 2000))))
        allowed = [i for i in seams[role] if rng.randrange(3)]
        pair.append(Problem(widths[role], widths[1 - role], offers[role], allowed, requests, limits))
    return tuple(pair)


def small(seed=566872):
    rng = Random(seed)
    for n in range(1, 7):
        for order in permutations(range(n)):
            yield problem(order, 2, rng)


def shifted(seed=235573, trials=160):
    rng = Random(seed)
    for _ in range(trials):
        block = rng.randint(2, 4)
        n = rng.randint(3, 5) * block
        shift = rng.randrange(n)
        order = [(i + shift) % n for i in range(n)]
        if rng.randrange(2):
            i, j = rng.randrange(n), rng.randrange(n)
            order[i], order[j] = order[j], order[i]
        yield problem(order, block, rng)


if __name__ == "__main__":
    print(path_audit(), flush=True)
    for generator in (small, shifted):
        sizes = [check(pair) for pair in generator()]
        print(generator.__name__, len(sizes), "cases", sum(sizes), "legal placements", flush=True)
