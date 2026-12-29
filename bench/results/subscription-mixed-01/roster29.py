"""Matching upper and lower witnesses for zero, one or two pairs of positions."""

from itertools import combinations

from polynomial import outgoing
from pricing import compile_rows, evaluate, events, incoming, trajectory, trials

PAIRS = ((480, 494), (481, 482), (488, 489), (495, 496), (499, 500))
FIRST = ((56, 57), 504, 162)
SECOND = ((216, 217), 1878, 150)


def price_for(*specs):
    return {
        "step": 4,
        "prices": [[t, -1] for cuts, _, _ in specs for t in cuts],
        "rows": [[2, list(cuts), [tag]] for cuts, tag, _ in specs],
    }


def alternate(released, toggle):
    assert len(released) == len(toggle) == 2
    result = []
    for (mass, ids), changes in zip(released, toggle, strict=True):
        assert 2 * mass == 1 and changes == sorted(set(changes))
        assert all(type(j) is int for j in changes)
        result.append(ids ^ set(changes))
    return result


def explicit(p, spec):
    """Check each short expression on every local subset, including unseen states."""
    (u, v), tag, count = spec
    both = {s for s, d in p.after.items() if u in p.span(d) and v in p.span(d)}
    assert len(both) == count and tag not in both
    linear = both | {tag}
    shift = tag - FIRST[1]
    products = {frozenset([a + shift, b + shift]) for a, b in PAIRS}
    tables, rhs = compile_rows(p, price_for(spec)["rows"])
    assert rhs == 128
    active = set()
    for key, group in events(p).items():
        if frozenset(group.values()) in products:
            active.add(key)
        for mask in range(4):
            if mask & ~sum(1 << bit for bit in group):
                continue
            selected = frozenset(src for bit, src in group.items() if mask >> bit & 1)
            term = len(selected & linear) + int(selected in products)
            assert tables.get(key, (0, 0, 0, 0))[mask] == 2 * term
    assert len(active) == len(products)
    return linear, active, products


def controls(p, z, specs, expressions):
    joint = price_for(*specs)
    linear, products = {}, {}
    for spec in specs:
        ids, keys, _ = expressions[spec]
        for table, members in [(linear, ids), (products, keys)]:
            for j in members:
                table[j] = table.get(j, 0) + 8
    rates = z.copy()
    for t, _ in joint["prices"]:
        assert rates[t] == 4
        rates[t] = 0
    result = {}
    for label, adjust, lift in (
        ("base", False, False),
        ("prices", True, False),
        ("row", False, True),
        ("joint", True, True),
    ):
        trial = {
            "prices": joint["prices"] if adjust else [],
            "rows": joint["rows"] if lift else [],
        }
        score, _ = evaluate(p, z, trial, 4)
        assert score == outgoing(
            p,
            rates if adjust else z,
            linear if lift else {},
            products if lift else {},
            8 * 64 * len(specs) * lift,
        )
        result[label] = score
    return result


def missing_pairs(p, z, x, y):
    """Classify all local hulls using complete column marginals."""

    def col(src):
        return p.items[src][1] % p.w

    def replay(selected):
        bill, loads = trajectory(p, selected)
        penalty = sum((v - 64) * rate for v, rate in zip(loads, z, strict=True))
        assert 8 * bill + penalty == 8 * 1949
        return bill, loads

    c1, left = replay(x)
    c2, right = replay(y)
    assert all(a + b <= 128 for a, b in zip(left, right, strict=True))
    cols = sorted({col(s) for s in x ^ y})
    assert len(cols) in (6, 7)
    covers = [0] * len(z)
    # Swapping the last differing column as well just exchanges outputs.
    for mask in range(1 << (len(cols) - 1)):
        swap = {c for j, c in enumerate(cols) if mask >> j & 1}
        changed = {s for s in x ^ y if col(s) in swap}
        a, first = replay(x ^ changed)
        b, second = replay(y ^ changed)
        assert a + b == c1 + c2
        ok = [t for t in range(len(z)) if max(first[t], second[t]) <= 64]
        bits = sum(1 << t for t in ok)
        for t in ok:
            covers[t] |= bits
    assert all(covers[t] >> t & 1 for t in range(len(z)))
    missing = [
        (u, v) for u, v in combinations(range(len(z)), 2) if not (covers[u] >> v & 1)
    ]
    for u, v in missing:
        # Tight expectations require two loads of 64. Every choice has odd sum.
        assert left[u] + right[u] == left[v] + right[v] == 128
        assert (left[u] + left[v]) % 2
        for c in cols:
            flips = sum(
                t in p.span(p.after[s]) for s in x ^ y if col(s) == c for t in (u, v)
            )
            assert flips % 2 == 0
    return dict(
        bills=[c1, c2],
        columns=cols,
        gaps=len(z),
        impossible=missing,
    )


def couplings(p, z, x, y, changes):
    assert p.slots == 64 and not p.rows and len(z) == 320
    # Exchange two stays on the second path without changing its bill.
    # The first history can buy one more unit of slack in either edition.
    first, second = changes["drop"]
    remove, add = changes["exchange"]
    assert all(type(s) is int for s in (first, second, remove, add))
    assert {first, second} <= x & y and remove == first and add in x - y
    assert first != second
    adjusted = y ^ {remove, add}
    result = missing_pairs(p, z, x, y)
    assert result["bills"] == [1939, 1959] and len(result["impossible"]) == 15
    witnesses = {}
    for src, allowed in (
        (None, set()),
        (first, {FIRST[0]}),
        (second, {SECOND[0]}),
    ):
        point = missing_pairs(p, z, x if src is None else x - {src}, adjusted)
        assert point["bills"] == [1939 + int(src is not None), 1959]
        assert set(point["impossible"]) == {FIRST[0], SECOND[0]} - allowed
        witnesses["exchange" if src is None else f"drop_{src}"] = point
    result["upper_witnesses"] = witnesses
    return result


def certificates(p, z, x, y, detected):
    expressions = {spec: explicit(p, spec) for spec in (FIRST, SECOND)}
    cases = {"first": (FIRST,), "second": (SECOND,), "both": (FIRST, SECOND)}
    result = {}
    for name, specs in cases.items():
        ledger = trials(p, z, price_for(*specs))
        costs = controls(p, z, specs, expressions)
        assert costs["joint"] == ledger["4"]["eighths"] == 8 * 1949 + 4 * len(specs)
        item = dict(trials=ledger, controls_eighths=costs)
        if len(specs) == 1:
            (spec,) = specs
            (u, v), _, _ = spec
            linear, _, products = expressions[spec]
            item["loads"] = [trajectory(p, ids)[1][u : v + 1] for ids in (x, y)]
            item["lhs"] = [
                len(ids & linear) + sum(pair <= ids for pair in products)
                for ids in (x, y)
            ]
            assert sum(item["lhs"]) == 129
        result[name] = item
    # Try one or two detected pairs at the same unit charge. Every
    # other combination would make a zero-priced capacity negative.
    accepted = []
    rejected = 0
    for count in (1, 2):
        for choice in combinations(detected, count):
            if any(not z[t] for pair in choice for t in pair):
                rejected += 1
            else:
                accepted.append(choice)
    assert accepted == [tuple(spec[0] for spec in specs) for specs in cases.values()]
    result["rejected_combinations"] = rejected
    # Remove the first two capacity prices and vary the first row on its own.
    # Above eight the direct DP remains valid but submodularity is lost.
    rates = z.copy()
    for t in FIRST[0]:
        rates[t] = 0
    ids, keys, _ = expressions[FIRST]
    stress = []
    tables, rhs = compile_rows(p, [[1, list(FIRST[0]), [FIRST[1]]]])
    for n in range(17):
        score = outgoing(
            p, rates, dict.fromkeys(ids, n), dict.fromkeys(keys, n), 64 * n
        )
        priced = {key: [n * q for q in table] for key, table in tables.items()}
        assert score == incoming(p, rates, priced, n * rhs)
        stress.append(score)
    result["first_stress_eighths"] = stress
    return result
