"""All alternate prices for one arbitrary cut, via two slopes per page interval."""

from itertools import accumulate

from direct import project

LIMIT = 24
INF = 10**16


def links(problem):
    """Between consecutive local requests, the held subset is constant."""
    if problem.rows:
        # The only nondominated whole-row offers in the archive are
        # single-word columns on rectangles smaller than the cache.
        assert problem.h == 1 and problem.w <= problem.slots
        return None
    groups = []
    for cohort in problem.cohorts:
        if not cohort:
            continue
        group = []
        ends = [*cohort.keys(), len(problem.batches)][1:]
        for (t, requests), u in zip(cohort.items(), ends, strict=True):
            ask = can = fees = 0
            for b, src in requests.items():
                ask |= 1 << b
                if src in problem.after:
                    can |= 1 << b
                    if problem.after[src] in problem.taxed:
                        fees |= 1 << b
            group.append((t, u, transitions(ask, can, fees)))
        groups.append(group)
    return groups


def transitions(ask, can, fees):
    """Only requested words can change. Price service, writes and validation."""
    arcs = []
    for old in range(4):
        missed = ask & ~old
        service = min(16 * missed.bit_count(), 24)
        for keep in range(4):
            if keep & ~can:
                continue
            cost = service + 8 * ((keep & missed).bit_count() + (keep & fees).bit_count())
            arcs.append((old, old & ~ask | keep, cost))
    return arcs


def fold(component, prefix, delta):
    """A word held between two local events pays for all intervening cuts."""
    forward = [[0, INF, INF, INF]]
    for t, u, arcs in component:
        old = forward[-1]
        best = [INF] * 4
        rent = prefix[u] - prefix[t]
        for i, j, c in arcs:
            v = old[i] + c + rent * j.bit_count()
            if v < best[j]:
                best[j] = v
        forward.append(best)
    optimum = forward[-1][0]
    back = [0, INF, INF, INF]
    for t, u, arcs in reversed(component):
        front = forward.pop()
        a, b, d, e = (x + y for x, y in zip(front, back, strict=True))
        assert min(a, b, d, e) == optimum and a < INF
        # Levels for loading 0, 1, 2 words cost a, min(b,d), e.
        # Their lower envelope has slopes 2, 1, 0 with optional ties.
        upper = max(2 * (a - min(b, d)), a - e)
        lower = 2 * (a - e) - upper
        for point in (upper, lower):
            if point > -2 * LIMIT:
                v = min(point, 2 * LIMIT) + 2 * LIMIT
                delta[t][v] += 1
                delta[u][v] -= 1
        nxt = [INF] * 4
        rent = prefix[u] - prefix[t]
        for i, j, c in arcs:
            w = c + rent * j.bit_count() + back[j]
            if w < nxt[i]:
                nxt[i] = w
        back = nxt
    assert back[0] == optimum
    return optimum


def envelope(groups, k, prices):
    """Every single-cut trial in O(requests + LIMIT times cuts)."""
    assert all(type(v) is int and 0 <= v <= LIMIT for v in prices)
    prefix = list(accumulate(prices, initial=0))
    n = 4 * LIMIT + 1
    delta = [[0] * n for _ in prefix]
    bound = sum(fold(c, prefix, delta) for c in groups) - k * prefix[-1]
    hist = [0] * n
    curves = []
    for t, base in enumerate(prices):
        row = delta[t]
        count, bill = 0, 0
        costs = []
        for v in range(n - 1, -1, -1):
            # Sum excess above this particular breakpoint, in sixteenths.
            if v % 2 == 0:
                x = v // 2 - LIMIT
                if 0 <= x + base <= LIMIT:
                    assert bill % 2 == 0
                    costs.append(bill // 2 + k * x)
            hist[v] += row[v]
            assert hist[v] >= 0
            count += hist[v]
            bill += count
        costs.reverse()
        assert len(costs) == LIMIT + 1
        curves.append([bound + costs[base] - d for d in costs])
    return bound, curves


def best_step(groups, k, vec, only=None):
    old, curves = envelope(groups, k, vec)
    candidates = range(len(vec) - 1) if only is None else [only]
    value, t, w = min(
        ((-max(curves[t]), t, curves[t].index(max(curves[t]))) for t in candidates)
    )
    out = list(vec)
    if -value > old:
        out[t] = w
    return -value, out


def fresh(model, prices):
    return project(model, prices, {}, [])[0]


def scan(model, prices):
    groups = links(model)
    k = model.slots
    p = list(prices)
    old = fresh(model, p)
    out = {"start": (old, p)}
    if groups is None:
        assert not any(p)
        out.update(dict.fromkeys(("boundary", "one", "eight", "shift"), (old, p)))
        return out
    out["boundary"] = best_step(groups, k, p, model.switch - 1)
    for i in range(8):
        score, q = best_step(groups, k, p)
        if i == 0:
            out["one"] = score, q
        if score == old:
            break
        assert score > old
        old, p = score, q
    out["eight"] = old, p
    for _ in range(4):
        top, best = best_step(groups, k, p)
        for t, v in enumerate(p):
            for drop in (1, 2, 4, 8):
                if drop <= v:
                    x = p.copy()
                    x[t] -= drop
                    score, q = best_step(groups, k, x)
                    if score > top:
                        top, best = score, q
        if top == old:
            break
        assert top > old
        old, p = top, best
    out["shift"] = old, p
    for value, vec in out.values():
        assert fresh(model, vec) == value
    assert out["one"][0] >= out["boundary"][0] >= out["start"][0]
    return out
