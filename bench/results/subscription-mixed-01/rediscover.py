"""Optional discovery. No face, LP or threshold optimizer is used by the verifier."""

from collections import Counter
from fractions import Fraction
from math import gcd, lcm

from columns import profiles
from compact import groups, matrix
from hull import maximize, mixture

from pricing import events, trials


def order_hits(p, profile, rep):
    """Place the implied (more frequent) event first in every live pair."""
    _, fixed, when = profile
    live = [[] for _ in p.batches]
    for bucket in events(p).values():
        sources = sorted(bucket.values())
        ids = [p.after[s] for s in sources]
        for t in set().union(*(p.span(j) for j in ids)):
            hits = [j for j in ids if t in p.span(j)]
            if len(hits) == 1:
                live[t].append((sources[0], hits[0], None))
            else:
                a, b = hits
                if b in fixed or a not in when or (a in rep and b in when[a]):
                    a, b = b, a
                assert b not in when or a in fixed or a in when[b]
                live[t].append((sources[0], a, b))
    return live


def half_rows(live, slots, probability, forced, rep):
    h = {i: probability[j] for i, j in rep.items()}
    h.update(dict.fromkeys(forced, 1))
    for t, pairs in enumerate(live):
        if not pairs:
            continue
        odd = [(h.get(a, 0) - h.get(b, 0), j) for j, a, b in pairs]
        chosen = {j for q, j in odd if 2 * q > 1}
        if (slots + len(chosen)) % 2 == 0:
            # Flip the cheapest choice. Break ties by destination order.
            _, j = min(odd, key=lambda item: abs(1 - 2 * item[0]))
            chosen ^= {j}
        hits = [a if j in chosen else b for j, a, b in pairs]
        lhs = Counter(rep[i] for i in hits if i in rep)
        rhs = (slots + len(chosen)) // 2 - sum(i in forced for i in hits)
        if sum(probability[j] * n for j, n in lhs.items()) > rhs:
            yield lhs, rhs, (t, sorted(chosen))


def direction(bounds, dual, paid):
    active = [
        (label, price)
        for price, (_, label) in zip(dual, bounds.values(), strict=True)
        if price and label is not None
    ]
    factor = lcm(*(x.denominator for _, x in active))
    delta = Counter({t: -factor for t in paid})
    rows = []
    for label, price in active:
        n = int(price * factor)
        if isinstance(label, int):
            delta[label] += n
        else:
            t, tags = label
            rows.append([n, [t], tags])
    common = gcd(*delta.values(), *(n for n, _, _ in rows))
    assert common > 0
    return dict(
        prices=[[t, n // common] for t, n in sorted(delta.items()) if n],
        rows=[[n // common, cuts, tags] for n, cuts, tags in rows],
    )


def paired_direction(p, z, released, paths):
    """Find pure parity obstructions between two paid positions on an equal pair."""
    assert len(paths) == len(released) == 2
    toggle = []
    data = []
    for (q, ids), (old_q, old) in zip(paths, released, strict=True):
        assert Fraction(q) == old_q == Fraction(1, 2)
        data.append(set(ids))
        toggle.append(sorted(set(ids) ^ old))
    tags = [[set() for _ in z] for _ in data]
    for group in events(p).values():
        for j, selected in enumerate(data):
            for s in group.values():
                if s in selected:
                    for t in p.span(p.after[s]):
                        tags[j][t] ^= {min(group.values())}
    by_signature = {}
    rows, prices = [], []
    for v, price in enumerate(z):
        if not price:
            continue
        key = frozenset(tags[0][v] ^ tags[1][v])
        for u in by_signature.get(key, ()):
            marked = tags[0][u] ^ tags[0][v]
            if len(marked) % 2:
                rows.append([2, [u, v], sorted(marked)])
                prices.extend([[u, -1], [v, -1]])
        by_signature.setdefault(key, []).append(v)
    assert rows and len(dict(prices)) == len(prices)
    return dict(prices=sorted(prices), rows=rows), toggle


def repairs(p, profile, paid, rows, paths):
    """Find inexpensive deletions and an exchange using the minimum face."""
    _, fixed, when = profile
    x, y = (set(ids) for _, ids in paths)

    def signature(src):
        return [t for t in paid if t in p.span(p.after[src])]

    def tied(selected):
        hits = {p.after[s] for s in selected}
        return fixed <= hits and all(
            d in when and when[d] <= hits for d in hits - fixed
        )

    assert tied(x) and tied(y)
    drop = [
        next(s for s in sorted(x & y) if signature(s) == cuts and tied(x - {s}))
        for _, cuts, _ in rows
    ]
    exchange = next(
        s
        for s in sorted(x - y)
        if signature(s) == signature(drop[0]) and tied(y ^ {s, drop[0]})
    )
    return {"drop": drop, "exchange": [drop[0], exchange]}


def discover(p, z, released, value):
    assert not p.rows
    (profile,) = profiles(p, z)
    assert profile[0] == value
    rep = groups(profile)
    keys = sorted(set(rep.values()))
    live = order_hits(p, profile, rep)
    loads, caps, edges = matrix(p, profile)
    paid = [t for t, price in enumerate(z) if price]
    target = sum(caps[t] for t in paid)
    costs = [sum(loads[t][k] for t in paid) for k in keys]
    bounds = {}

    def add(row, limit, label=None):
        assert limit >= 0
        key = tuple(row.get(k, 0) for k in keys)
        if key not in bounds or bounds[key][0] > limit:
            bounds[key] = limit, label

    for t, (row, cap) in enumerate(zip(loads, caps, strict=True)):
        if sum(row.values()) > cap:
            add(row, cap, t)
    for k in keys:
        add({k: 1}, 1)
    for a, b in sorted(edges):
        add({a: 1, b: -1}, 0)
    toggle = changes = None
    for _ in range(12):
        constraints = [(row, bound) for row, (bound, _) in bounds.items()]
        x, mu = maximize(costs, constraints)
        if sum(n * v for n, v in zip(costs, x, strict=True)) < target:
            proposed = direction(bounds, mu, paid)
            break
        prob = dict(zip(keys, x, strict=True))
        additions = list(half_rows(live, p.slots, prob, profile[1], rep))
        if additions:
            for row, cap, label in additions:
                add(row, cap, label)
            continue
        paths = mixture(p, profile, prob)
        if len(paths) == 1:
            assert 8 * p.primal(paths[0][1])["cost"] == value
            return None, None, None
        proposed, toggle = paired_direction(p, z, released, paths)
        changes = repairs(p, profile, paid, proposed["rows"], paths)
        break
    else:
        raise ValueError("did not settle within twelve rounds")
    candidates = trials(p, z, proposed)
    scores = [(r["eighths"], -int(s)) for s, r in candidates.items() if "eighths" in r]
    improved, step = max(scores)
    assert improved > value
    proposed["step"] = -step
    return proposed, toggle, changes
