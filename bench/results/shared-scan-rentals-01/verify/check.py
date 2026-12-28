"""Independent small-state cross-check of the proposed priced-reuse evidence."""

from collections import Counter
from heapq import heapify, heappop, heappush
from itertools import product
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prices import Oracle, deficit, online
from limits import ablation


def bits(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length() - 1
        mask ^= bit


def mask(ids):
    return sum(1 << i for i in ids)


def parts(full):
    v = full
    while True:
        yield v
        if not v:
            return
        v = (v - 1) & full


def offers(edges, prices):
    # Items are bitsets with prices. Covering operations can overlap freely.
    left, right, single = prices
    operations = [(1 << i, price) for i, price in enumerate(single)]
    for j, rates in enumerate((left, right)):
        for endpoint, price in rates.items():
            hit = mask(i for i, pair in enumerate(edges) if pair[j] == endpoint)
            operations.append((hit, price))
    return operations


def covers(n, operations):
    # Serve the lowest missing bit with one action, then solve the strict subset.
    cost = [0]
    for t in range(1, 1 << n):
        low = t & -t
        cost.append(min(w + cost[t & ~take] for take, w in operations if take & low))
    return cost


def shortest(previous, valid, builds, fee, stale, requested, operations):
    """Bellman update via primitive actions, including evict-and-rebuild and prefetch."""
    dist = {}
    for old, value in previous.items():
        for keep in parts(old & ~stale):
            key = keep, requested & ~keep
            candidate = value + sum(fee[i] for i in bits(keep))
            if key not in dist or candidate < dist[key]:
                dist[key] = candidate
    queue = [(value, held, left) for (held, left), value in dist.items()]
    heapify(queue)
    while queue:
        value, held, left = heappop(queue)
        if dist[held, left] != value:
            continue

        def relax(next_state, todo, charge):
            key = next_state, todo
            v = value + charge
            if key not in dist or v < dist[key]:
                dist[key] = v
                heappush(queue, (v, next_state, todo))

        for i, build in enumerate(builds):
            bit = 1 << i
            if held & bit:
                relax(held ^ bit, left, 0)
            elif held | bit in valid:
                relax(held | bit, left & ~bit, build)
        for take, w in operations:
            if left & take:
                relax(held, left & ~take, w)
    return {held: dist[held, 0] for held in valid}


def rental_cost(prices, visit):
    left, right, direct = prices
    plan = visit.rental
    # Reprice the selected options at their actual charges.
    return (
        sum(left[u] for u in plan.left)
        + sum(right[v] for v in plan.right)
        + sum(direct[i] for i in plan.singles)
    )


def example():
    edges = [(0, 0)]
    policy = online.Policy(edges, [3], lambda _: True)
    exact = ({0: 1}, {0: 3}, (3,))
    result = policy.serve(policy.empty, [0], *exact)
    assert result.funding.credit == (1,) and result.built == set()
    assert deficit(edges, [0], exact, 1, result.funding.credit) == 0
    chosen = exact[2][0]
    assert chosen - result.funding.cost == 2
    print("Exact funding, optional direct service: X=1 R=3 D1=0 R-X=2.")

    cheap = ({0: 1}, {0: 6}, (3,))
    expensive = ({0: 100}, {0: 6}, (3,))
    free = ({0: 0}, {0: 6}, (3,))
    for forecast, actual, expected in (
        (cheap, expensive, (100, 3, 99, 0)),
        (expensive, free, (3, 0, -3, 3)),
    ):
        v = policy.serve(policy.empty, {0}, *forecast)
        r = rental_cost(actual, v)
        c = r + 3 * len(v.built)
        optimum = covers(1, offers(edges, actual))[1]
        delta = r - v.funding.cost
        d = deficit(edges, {0}, actual, 1, v.funding.credit)
        assert (c, optimum, delta, d) == expected
        assert c > 3 * optimum and c <= 3 * optimum + delta + 3 * d
    print("Each correction term is necessary on a separate one-request example.")


def exercise():
    if not __debug__:
        raise RuntimeError("Assertions required")
    example()
    assert ablation() == {
        "discounts": {"funded": 3, "altered_rent": 4},
        "matching": {"greedy": 1, "cover": 2},
    }
    edges = [(0, 0), (0, 1), (1, 0), (0, 0)]
    builds = (1, 3, 2, 4)
    families = [
        (lambda c: c.bit_count() <= 1, 2),
        (lambda c: c.bit_count() <= 2, 3),
        (lambda c: c.bit_count() <= 3, 4),
        (lambda c: c & 3 != 3 and c & 14 != 14, 3),
        (lambda c: sum((1, 3, 2, 1)[i] for i in bits(c)) <= 3, 3),
        (lambda c: True, 2),
    ]
    rates = [
        ({0: 9, 1: 6}, {0: 9, 1: 6}, builds),
        ({0: 0, 1: 4}, {0: 5, 1: 2}, (1, 0, 1, 3)),
        ({0: 1, 1: 2}, {0: 2, 1: 7}, builds),
        ({0: 4, 1: 7}, {0: 0, 1: 3}, builds),
        ({0: 1, 1: 0}, {0: 3, 1: 2}, (0, 1, 2, 1)),
    ]
    totals = Counter()
    for (fits, d), scale, seed in product(families, (1, 2, 3, 8), range(5)):
        valid = {b for b in range(16) if fits(b)}
        policy = online.Policy(edges, builds, lambda s: fits(mask(s)), scale=scale)
        state = policy.empty
        offline = {0: 0}
        beta = (scale + 1) * d - 1
        oracle = Oracle(policy)
        assert oracle.beta == beta
        paid = adjust = total_x = rents = 0
        events = []
        for t in range(16):
            fees = (
                (0, 0, 0, 0)
                if seed == 0 or t < 8
                else tuple((seed + i + t) % 4 if i == t % 4 else 0 for i in range(4))
            )
            stale = 0 if t < 8 else (11 * t + seed) % 16
            wanted = 15 if t < 8 else ((3 * t + seed) % 16)
            actual = rates[(t + seed) % 5]
            forecast = rates[0 if t < 8 else ((7 * t + seed) % 5)]
            ids = frozenset(bits(wanted))
            invalid = frozenset(bits(stale))
            events.append((fees, invalid, ids, actual))
            acts = offers(edges, actual)
            offline = shortest(offline, valid, builds, fees, stale, wanted, acts)
            direct = covers(4, acts)
            old = state
            state, m = policy.maintain(state, fees, invalid)
            for i, v in enumerate(old):
                target = 0 if stale >> i & 1 else max(0, v - scale * fees[i]) if v > 0 else v
                assert state[i] == target
            assert m == sum(fees[i] for i in range(4) if state[i] > 0)
            v = policy.serve(state, ids, *forecast)
            missed = wanted & ~mask(v.hits)
            pending = missed & ~mask(v.built)
            x = v.funding.credit
            X = sum(x)
            assert X == sum(x[i] for i in bits(missed))
            for i in bits(pending):
                u, w = edges[i]
                assert i in v.rental.singles or u in v.rental.left or w in v.rental.right
            r = rental_cost(actual, v)
            if (seed + t) % 4 == 0:
                # Override the predicted cover with valid direct-only purchases.
                r = sum(actual[2][i] for i in bits(pending))
                totals["overrides"] += 1
                totals["nonempty_overrides"] += int(bool(pending))
            assert r >= direct[pending]
            gap = {}
            for s in {1, scale}:
                gap[s] = max(
                    sum(x[i] for i in bits(sub)) - s * direct[sub] for sub in parts(missed)
                )
                assert gap[s] == deficit(edges, frozenset(bits(missed)), actual, s, x)
                totals["deficits"] += 1
            assert X <= direct[wanted] + gap[1]
            assert X <= direct[missed] + gap[1]
            total_x += X
            rents += r
            paid += m + sum(builds[i] for i in v.built) + r
            adjust += scale * (r - X) + beta * gap[scale]
            state = v.state
            counter = sum(abs(y) for y in state)
            trial = -sum(y for y in state if y < 0)
            remaining = tuple(scale * b - abs(y) for y, b in zip(state, builds, strict=True))
            for b, value in offline.items():
                phi = (
                    (beta - scale - 1) * counter + trial + beta * sum(remaining[i] for i in bits(b))
                )
                assert scale * paid + phi <= scale * beta * value + adjust
                totals["offline_endpoints"] += 1
            assert scale * paid <= scale * rents + (1 if seed == 0 else 2) * total_x
            totals["prefixes"] += 1
            totals["correction_needed_prefixes"] += int(paid > beta * min(offline.values()))
        _, expected = oracle.run(events)
        assert expected == min(offline.values())
        totals["traces"] += 1
    print("Independent action graph and subset-DP checks passed.")
    for key in sorted(totals):
        print(key, totals[key])


if __name__ == "__main__":
    exercise()
