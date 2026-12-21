"""Independently enumerate all native read sets and legal three-state deployments on tiny graphs."""

from collections import Counter
from itertools import product
from random import Random

from route_layout import Layout, Prices, Probe, require
from route_cut import Design, Placement, solve
from duplex_exhaust import geometry
from demand_exhaust import subsets


def routes(design, probe, prices):
    """Retain every cheapest read and the directory entries it needs, including tied object scans."""
    layout = design.layout
    universe = [(r, i) for r, widths in enumerate(layout.lengths) for i in range(len(widths))]
    best = None
    witnesses = set()
    for read in subsets(universe):
        native = sum(layout.lengths[r][i] for r, i in read)
        calls = sum(i in layout.stripes[r] or (r, i - 1) not in read for r, i in read)
        for wild in (False, True) if probe.wildcard else (False,):
            if wild and not all((1, i) in read for i in probe.wildcard):
                continue
            links = frozenset((r, i) for r, ranks in enumerate(probe.requested) for i in ranks
                              if (r, i) not in read and not (wild and r == 0))
            if links and not design.shortcuts:
                continue
            if not all(i in layout.offers[r] for r, i in links):
                continue
            if not all((1 - r, j) in read for r, i in links for j in layout.offers[r][i]
                       if r or not probe.wildcard or j in probe.wildcard):
                continue
            cost = native + prices.call * calls + prices.lookup * len(links)
            if best is None or cost < best:
                best, witnesses = cost, set()
            if cost == best:
                witnesses.add((read, links, wild))
    return best, witnesses


def placements(layout):
    """Zero means inline alone, one retains a map too, and two replaces the payload with a map."""
    for states in product(range(3), repeat=len(layout.keys)):
        dropped = frozenset(k for k, s in zip(layout.keys, states, strict=True) if s == 2)
        if any((1 - r, j) in dropped for r, i in dropped for j in layout.offers[r][i]):
            continue
        mappings = frozenset(k for k, s in zip(layout.keys, states, strict=True) if s != 0)
        gain = sum(layout.lengths[r][i] for r, i in dropped) - 22 * len(mappings)
        yield Placement(dropped, mappings, gain)


def check(design, probes, prices):
    hard, conditional, winners = set(), set(), []
    for query in probes:
        value, choices = routes(design, query, prices)
        current = solve(design, query, prices)
        require(current.price == value and any(current.native == paid and current.wildcard == wild
                for paid, _, wild in choices), "changed query cost or selected native set")
        hard.update(current.implications)
        conditional.update(current.conditional)
        winners.append(choices)
    cases = Counter(instances=1, probes=len(probes), conditional=len(conditional))
    possible = []
    for item in placements(design.layout):
        expected = all(any(not item.omitted & paid and maps <= item.mappings
                       for paid, maps, _ in group) for group in winners)
        active = {0}
        for nodes, keys in ((design.omit, item.omitted), (design.maps, item.mappings)):
            for key, vertex in nodes.items():
                if (key in keys) != bool(key[0]):
                    active.add(vertex)
        actual = (all(i not in active or j in active for i, j in hard) and
                  all(a not in active or b in active or m in active for a, b, m in conditional))
        require(expected == actual, "projection accepts a different assignment")
        cases["legal"] += 1
        if actual:
            possible.append(item)
            cases["preserving"] += 1
    for keep, table, indexed in product((False, True), repeat=3):
        result, history = design.place(hard, conditional, keep_all=keep, fixed_table=table, indexed=indexed)
        cases["searches"] += 1
        cases["cuts"] += len(history)
        reference = [v for v in possible if (not keep or not v.omitted) and
                     (not table or len(v.mappings) == len(design.maps))]
        if indexed:
            reference = [Placement(v.omitted, v.mappings, v.savings - 40 * len({r for r, _ in v.mappings}))
                         for v in reference]
        require(result in reference and result.savings == max(v.savings for v in reference), "storage optimum")
        for query, choices in zip(probes, winners, strict=True):
            route = solve(design, query, prices, result)
            require(any(read == route.native and not read & result.omitted and wild == route.wildcard
                        and links <= result.mappings for read, links, wild in choices), "missing optimal extension")
    return cases


def instances(trials=160):
    rng = Random(74940)
    for _ in range(trials):
        n = rng.randint(1, 3)
        permutation = list(range(n * 2))
        shift = rng.randrange(n * 2)
        if rng.randrange(2):
            rng.shuffle(permutation)
        else:
            permutation = permutation[shift:] + permutation[:shift]
        offers = geometry(permutation, 2)[0]
        lengths = tuple(tuple(rng.choice((30, 40, 64, 86, 108)) for _ in range(n)) for _ in range(2))
        layout = Layout(lengths, offers, limit=rng.choice((108, 196, 1024)))
        probes = []
        for _ in range(rng.randint(1, 3)):
            a = tuple(sorted(rng.sample(range(n), rng.randint(1, n))))
            b = tuple(sorted(rng.sample(range(n), rng.randint(0, n))))
            wild = ()
            if rng.randrange(2):
                options = [tuple(range(i, j)) for i in range(n) for j in range(i + 1, n + 1)
                           if all(set(offers[0][rank]) & set(range(i, j)) for rank in a if rank in offers[0])]
                wild = rng.choice(options)
            probes.append(Probe(a, b, wild))
        prices = Prices(rng.choice((0, 16, 64)), rng.choice((0, 22, 30, 86)))
        yield Design(layout, shortcuts=bool(rng.randrange(4))), probes, prices


def dilemma():
    """A tied native wildcard or paid POS map, interacting with an attractive opposite deletion."""
    direct = {0: (0,), 1: (1,)}
    layout = Layout(((90, 30), (30, 86)), (direct, direct))
    return Design(layout), (Probe((0,)), Probe((0,), (0,), (0, 1))), Prices(64, 86)


def audit():
    counts = check(*dilemma())
    for sample in instances():
        counts.update(check(*sample))
    return counts


if __name__ == "__main__":
    print(audit())
