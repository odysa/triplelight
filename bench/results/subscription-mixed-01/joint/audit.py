"""Rebuild raw schedules and check the support theorem without importing either archive."""

from collections import Counter
from fractions import Fraction
from itertools import chain, product
from math import comb, prod

from bounds import Objective
from discovery import rediscover
from geometry import Hull, allowed
from inventory import CAPACITY, Model, variants
from moment import certify
from parity import verify as verify_parity
from partition import classify
from strong import A, B, lift, verify


def scan(c, paths):
    m = Model(c, paths)
    h = Hull(m)
    excluded = sorted(
        tuple(sorted(subset))
        for code in h.reject
        for subset in product(*(h.groups[j] for j in allowed(code)))
    )
    # Test all maximal feasible class sets with actual history reconstruction.
    maximum = []
    for code in range(len(h.accept)):
        if not h.accept[code] or any(
            h.accept[code | 1 << j] for j in allowed((len(h.accept) - 1) ^ code)
        ):
            continue
        omit = sorted(
            chain.from_iterable(g for j, g in enumerate(h.groups) if not code >> j & 1)
        )
        witnesses = h.evidence[h.survive[code]]
        for index in witnesses:
            ids = m.common.union(
                *(g[j] for g, j in zip(m.histories, m.atoms[index], strict=True))
            )
            _, loads = c.price(ids)
            assert all(x <= CAPACITY or t in omit for t, x in enumerate(loads))
        maximum.append(omit)
    weights = [
        prod((1 << len(h.groups[j])) - 1 for j in allowed(code)) << h.free
        for code in range(len(h.accept))
    ]
    assert sum(weights) == 1 << c.gaps
    return {
        "columns": m.columns,
        "atoms": len(m.atoms),
        "regions": len(h.accept),
        "systems": len(h.evidence),
        "minimal_rejections": excluded,
        "maximal_omissions": maximum,
        "accepted_sets": sum(n for n, ok in zip(weights, h.accept, strict=True) if ok),
    }


def triple(case, paths):
    m = Model(case, paths)
    assert m.columns == [12, 66, 70, 119, 152, 165, 221]
    assert all(g == (Fraction(1, 2), Fraction(1, 2)) for g in m.rows)
    counter = 0
    for atom in m.atoms:
        ids = m.common.union(*(g[j] for g, j in zip(m.histories, atom, strict=True)))
        a, b, c, d, _, f, g = (1 - j for j in atom)
        _, live = case.price(ids)
        assert live[56] == 61 + a + 2 * b + 2 * f + g
        assert live[58] == 61 + a + d + 2 * f + g
        assert live[216] == 62 + 2 * b + c + d
        if live[56] == live[216] == 64 and live[58] <= 64:
            assert f == 0
            counter += 1
    return counter


def inspect29(case, z, keep, paths, evidence):
    maps = dict(variants(paths, evidence))
    report = verify(case, z, maps, keep)
    report["parity"] = verify_parity(case, keep, report)
    report["search"] = rediscover(case, z, maps["pair"])
    report["tight_triple_choices"] = triple(case, maps["pair"])
    maps["lifted"] = lift(maps["pair"])
    report["moment"].update(certify(case, z, maps["lifted"], report["neither"]))
    report["correlations"] = classify(case, z, maps["lifted"])
    points = {}
    for name, mix in maps.items():
        entry = scan(case, mix)
        entry["bills"] = [case.price(k)[0] for _, k in mix]
        points[name] = entry
    assert len(points["raw"]["minimal_rejections"]) == 15
    assert points["pair"]["minimal_rejections"] == [A, (56, 58, 216), B]
    assert points["first"]["minimal_rejections"] == [B]
    assert points["second"]["minimal_rejections"] == [A]
    assert points["lifted"]["minimal_rejections"] == [A, B]
    assert points["lifted"]["accepted_sets"] == 9 * (1 << 316)
    assert points["pair"]["accepted_sets"] == 17 * (1 << 315)
    report["variants"] = points
    return report


def study(archive):
    counts = Counter()
    rows = []
    mixed = {}
    details = None
    tests = {}
    ranks = {}
    evidence = archive.evidence
    for i, c, z, keep, p in archive.cases():
        baseline = Objective(c, z)
        price, _ = baseline.solve()
        goal, loads = c.price(keep)
        assert len(c.terms) % 2 == 0 and loads[-1] == 0 and max(loads) <= 64
        mean = [0] * c.gaps
        expected = 0
        for q, ids in p:
            cost, live = c.price(ids)
            assert baseline.score(ids) == price
            expected += q * cost
            for t, load in enumerate(live):
                mean[t] += q * load
        assert price == 8 * expected and max(mean) <= 64
        assert all(mean[t] == 64 for t in z)
        item = evidence["directions"].get(str(i))
        strengthened = price
        if item and i != 29:
            assert all(len(P) == 1 for _, P, _ in item["rows"])
            strengthened, _ = Objective(c, z, [item]).solve()
            tests[i] = []
            for mask in range(1, 1 << len(item["rows"])):
                active = [item["rows"][j] for j in allowed(mask)]
                attempted = dict(item, rows=active)
                trial, _ = Objective(c, z, [attempted]).solve()
                tests[i].append(([r[1][0] for r in active], trial - price))
        assert price <= strengthened <= 8 * goal
        assert (strengthened + 7) // 8 + (i == 29) == goal
        counts.update(
            {
                "ordinary": price,
                "single": strengthened,
                "ordinary_ceil": (price + 7) // 8,
                "single_ceil": (strengthened + 7) // 8,
                "feasible": goal,
            }
        )
        rows.append([i, c.gaps, max(loads), goal, price, strengthened])
        if price < 8 * goal:
            assert strengthened > price or i == 29
            ranks[i] = [
                2 if i == 29 else 1,
                2 if i == 29 else int((price + 7) // 8 < goal),
            ]
        if len(p) > 1:
            assert not c.full
            m = scan(c, p)
            bad = m["minimal_rejections"]
            assert bad and all(len(x) == 1 for x in bad)
            assert m["accepted_sets"] == 1 << (c.gaps - len(bad))
            mixed[i] = m
            counts.update(
                {
                    "forbidden_singletons": len(bad),
                    "pairs_scanned": comb(c.gaps, 2),
                    "blocked_pairs": comb(c.gaps, 2) - comb(c.gaps - len(bad), 2),
                }
            )
        else:
            assert p[0][1] == keep
            counts["deterministic"] += 1
        if i == 29:
            details = inspect29(c, z, keep, p, evidence)
    assert len(rows) == 40 and len(mixed) == 8 and counts["forbidden_singletons"] == 104
    assert counts["pairs_scanned"] == 417017
    return dict(
        inputs=archive.anchor,
        totals=dict(counts),
        rows=rows,
        mixtures=mixed,
        roster29=details,
        fixed_price_controls=tests,
        minimum_support=ranks,
    )
