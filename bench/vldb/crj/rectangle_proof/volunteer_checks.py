"""Reproducible prices. No timing or native process measurements."""
import argparse
from collections import Counter
from fractions import Fraction as F
from itertools import combinations, product
import json

from .elections import Election, SEEDED
from .rank_shapes import laggard
from .slot_checks import _supports, Grid, shape
from .volunteer import continuous, finite, overflow, staged, volunteer


def _subset_price(probabilities, width):
    result = F(0)
    for selected in product((False, True), repeat=len(probabilities)):
        if sum(selected) >= width:
            term = F(1)
            for yes, p in zip(selected, probabilities):
                term *= p if yes else 1 - p
            result += term
    return result


def _all_splits(n, width, tau, stats):
    best = F(0)
    for x in range(1, n + 1):
        for sizes in _supports(n - x, n - x):
            active = [volunteer(s, tau) for s in sizes if s > tau]
            tail = overflow(active, width)
            if len(active) <= 5:
                if tail != _subset_price(active, width):
                    raise ArithmeticError("truncated polynomial disagrees with all coin outcomes")
                stats["tail_checks"] += 1
            best = max(best, x * (1 - volunteer(x, tau) * (1 - tail)))
            stats["partitions"] += 1
    return best


def _stage_game(width, owners, x, y):
    # Enumerate the deterministic seed decisions, then find the minimum
    # of the max of the two prices over all two-point mixtures.
    vertices = set()
    for k in range(width + 1):
        for selected in combinations(range(owners), k):
            exposed = [i for i in range(owners) if i not in selected]
            initial = F(x * len(exposed), owners)
            later = F((x + y) * len(exposed), owners) if k == width else F(0)
            vertices.add((initial, later))
    best = min(max(v) for v in vertices)
    for (a, b), (c, d) in combinations(sorted(vertices), 2):
        if a - b != c - d:
            probability = (d - c) / (a - b - c + d)
            if 0 < probability < 1:
                best = min(best, a * probability + c * (1 - probability))
    return best


def envelopes():
    stats = Counter()
    for n in range(2, 13):
        for w in range(1, min(5, n)):
            for scale in (F(1), F(13, 10), F(2)):
                tau = scale * F(n, 4 * w)
                exact, _, _ = finite(n, w, tau)
                if exact != _all_splits(n, w, tau, stats):
                    raise ArithmeticError("balanced supports did not maximize the exact price")
                _, high, _ = continuous(w, scale, 8)
                if exact > n * high:
                    raise ArithmeticError("continuous envelope too small")
                stats["finite"] += 1
    for w, m, x, y in product(range(1, 6), range(2, 11), range(1, 5), (1, 2)):
        if w < m:
            if _stage_game(w, m, x, y) != staged(w, m, x, y):
                raise ArithmeticError("two-stage game disagreement")
            stats["stage_games"] += 1

    rows = []
    for w in (1, 2, 4, 8, 16, 31):
        scale = F(13, 10)
        lo, hi, witness = continuous(w, scale)
        unit, initial, extra = 4 * w, 5, 2
        population = 2 * w * initial + extra
        lower = staged(w, 2 * w, initial, extra) / population
        positions = F(w**w, (w + 1)**(w + 1))
        # Round outwards to avoid very large exact denominators in the receipt.
        lower_tick = lo * unit * 10**8
        upper_tick = hi * unit * 10**8
        rows.append(dict(width=w, scale=str(scale), stage_lower=str(unit * lower),
                         sample_upper=str(unit * positions),
                         offer_interval=[int(lower_tick), -(-upper_tick // 1)],
                         rivals=witness[0], fraction=str(witness[1])))
    worst, support, rivals = finite(128, 31, F(128 * 13, 10 * 4 * 31))
    return dict(stats=stats, normalized=rows, absolute_128=dict(price=str(worst), support=support,
                                                               rivals=rivals))


def _sample(base, seed):
    row = {}
    chosen = {}
    for mode in SEEDED:
        trial = Election(mode, seed=seed)
        jumps = base.reprice(trial)
        row[mode] = [jumps, trial.builds, trial.spare, trial.coins]
        chosen[mode] = set(trial.bits)
        if mode.endswith("+") and (jumps > row[mode[:-1]][0]
                                   or not chosen[mode] >= chosen[mode[:-1]]):
            raise ArithmeticError("an optional grant displaced a successful candidate")
    return row


def _fixture(name, n, seeds):
    grid = Grid(laggard(n) if name == "laggard" else shape(name, n))
    base = Election("price")
    raw = grid.measure("reset", election=base)
    fixed = raw["contact_ordinal_checks"] - raw["rank_jumps"]
    facts = len({(root, v) for role, root, v, _ in grid.events if role == 0 and v is not None})
    if len(base.queries) > facts or sum(base.queries.values()) != raw["rank_jumps"]:
        raise ArithmeticError("inconsistent fact accounting")
    price = F(135429, 100000) * F(n, 4 * 31)
    if base.bound > price * len(base.queries):
        raise ArithmeticError("first-use bound exceeds the certified price")
    observations = [_sample(base, seed) for seed in range(seeds)]
    deterministic = {}
    if name == "laggard":
        expected = (n - 1) * (n // 32 - 1) + 1
        for policy in ("fold", "reset", "fill", "deficit", "discount", "labels"):
            check = grid.measure(policy)
            deterministic[policy] = check["rank_jumps"]
            if check["rank_jumps"] != expected:
                raise ArithmeticError("last-hub obstruction failed")
        if base.cost != expected * (1 - (1 - base.threshold / (n // 32))
                                     * (1 - (1 - base.threshold / (n // 32)) ** 31)):
            raise ArithmeticError("last-hub threshold pricing failed")
    full = {}
    for mode in SEEDED:
        actual = Election(mode, seed=42)
        result = grid.measure("reset", election=actual)
        expected = observations[42][mode]
        if [result["rank_jumps"], actual.builds, actual.spare, actual.coins] != expected:
            raise ArithmeticError("sampled repricing disagrees with physical lookups")
        if (actual.updates != base.updates or result["contact_ordinal_checks"] != fixed + expected[0]
                or result["pairs"] != raw["pairs"]):
            raise ArithmeticError("assignment stream or ordinal decomposition changed")
        full[mode] = dict(nodes=result["mask_nodes"], masks=result["mask_bytes"],
                          rebuilds=result["slot_builds"], slots=result["slot_used"],
                          checks=result["contact_ordinal_checks"])
    return dict(family=name, n=n, price=grid.optimum, events=raw["events"], visits=raw["pairs"],
                checks_without_jumps=fixed, deterministic=deterministic,
                forward_facts=facts, reached_owner_facts=len(base.queries),
                opportunities=sum(base.queries.values()), exact_offers=str(base.cost),
                exact_positions=str(base.uniform), cutoff_bound=str(base.bound),
                seed42=full, samples=observations)


def grid():
    names = ("skew", "split", "striped", "front", "surplus", "mixed", "laggard")
    return [_fixture(name, 128, 256) for name in names] + [_fixture("laggard", 256, 256)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("section", choices=("envelopes", "grid"))
    section = parser.parse_args().section
    print(json.dumps(grid() if section == "grid" else envelopes(), sort_keys=True))
