"""End-to-end cost checks, including a deterministic stress trace and ablations."""

import json
import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit import Oracle, brute_cost, online


def simulate(p, events):
    state = p.empty
    background = charged = rentals = arrivals = hits = 0
    for rates, obsolete, wanted, prices in events:
        state, fee = p.maintain(state, rates, obsolete)
        background += fee
        visit = p.serve(state, wanted, *prices)
        hits += len(visit.hits)
        state = visit.state
        rentals += visit.rental.cost
        arrivals += len(visit.built)
        charged += fee + visit.cost
    return dict(total=charged, maintain=background, rent=rentals, builds=arrivals, hits=hits)


def cyclic(k, b, steps):
    p = online.Policy([(i, i) for i in range(k + 1)], [b] * (k + 1), lambda s: len(s) <= k)
    single = [1] * (k + 1)
    rates = {i: 1 for i in range(k + 1)}
    events = []
    state = p.empty
    for i in range(steps):
        wanted = frozenset([i % (k + 1)])
        assert all(state[j] <= 0 for j in wanted)
        for _ in range(2 * b):
            batch = (p.empty, frozenset(), wanted, (rates, rates, single))
            events.append(batch)
            visit = p.serve(state, batch[2], *batch[3])
            state = visit.state
            if visit.built:
                break
        else:
            raise AssertionError("unexpected wait")
    # Avoid recomputing the same DP transitions on the periodic trace.
    oracle = Oracle(p)
    moves = {i: oracle.service(frozenset([i]), (rates, rates, single)) for i in rates}
    opt = {frozenset(): 0}
    for _, _, wanted, _ in events:
        step = moves[next(iter(wanted))]
        opt = {t: min(v + step[s, t] for s, v in opt.items()) for t in oracle.caches}
    report = simulate(p, events)
    paid = report["total"]
    best = min(opt.values())
    # Every kth admission beyond the initial fill drains a full cache by b.
    assert len(events) == steps * b + (steps - 1) // k * b
    assert paid == len(events) + steps * (b - 1)
    assert paid <= (2 * k + 1) * best
    if steps <= 12:
        assert oracle.run(events) == (paid, best)
    return dict(
        k=k,
        b=b,
        phases=steps,
        rounds=len(events),
        online=paid,
        opt=best,
        factor=2 * k + 1,
        ratio=round(paid / best, 6),
    )


def deterministic_stream(length, seed, scale):
    def number(bound):
        nonlocal seed
        seed = (seed * 16807) % 2147483647
        return seed % bound

    p = online.Policy(
        [(0, 0), (0, 1), (1, 0), (1, 1), (1, 2)],
        [7, 3, 7, 6, 2],
        lambda s: sum((1, 1, 1, 2, 1)[i] for i in s) <= 3,
        scale=scale,
    )
    events = []
    for _ in range(length):
        fees = tuple(number(4) for _ in p.b)
        stale = frozenset(i for i in range(p.n) if number(8) == 0)
        wanted = frozenset(i for i in range(p.n) if number(5) < 4)
        left = {i: 1 + number(8) for i in range(2)}
        right = {i: 1 + number(8) for i in range(3)}
        single = tuple(1 + number(b) for b in p.b)
        events.append((fees, stale, wanted, (left, right, single)))
    oracle = Oracle(p)
    stats = simulate(p, events)
    total, best = oracle.run(events)
    assert total == stats["total"]
    decomposed = 0
    fresh = 0
    for _, _, ids, prices in events:
        fresh += brute_cost(p.edges, ids, *prices)
        decomposed += sum(brute_cost(p.edges, [i], *prices) for i in ids)
    return dict(online=stats, offline=best, recompute=fresh, independent=decomposed)


def ablation():
    # Same initial reservations and prices, different orders of credit use.
    p = online.Policy([(0, 0), (1, 1)], (2, 2), lambda s: len(s) <= 1)
    high = {0: 5, 1: 5}
    old = (0, -1)
    a = p.serve(old, (0, 1), high, high, p.b)
    assert a.funding.credit == (2, 1) and a.funding.cost == 3
    assert a.built == {1} and a.state == (0, 0)
    # The reverse order spends one on drainage, keeps one on 0, then spends
    # the last unit on drainage. Both keys now need direct payment.
    bad = list(old)
    waiting = set()
    for i in (0, 1):
        amount = a.funding.credit[i]
        j = 1 - i
        if bad[j]:
            drain = min(-bad[j], amount)
            amount -= drain
            bad[j] += drain
        bad[i] -= amount
        if -bad[i] < p.b[i]:
            waiting.add(i)
    assert bad == [0, 0] and waiting == {0, 1}
    reverse_cost = brute_cost(p.edges, waiting, high, high, p.b)
    assert reverse_cost == 4 > a.funding.cost
    # A greedy matching can be strictly weaker than the augmenting-path solver.
    e = [(0, 0), (0, 1), (1, 0)]
    sides = {0: 1, 1: 1}
    x = online.cover(e, [0, 1, 2], sides, sides, [3, 3, 3])
    assert x.credit == (0, 1, 1) and x.cost == 2
    # Taking all three requests in order with an irrevocable first unit
    # leaves both other requests blocked. No endpoint alone covers all three.
    left, right = dict(sides), dict(sides)
    greedy = 0
    for u, v in e:
        take = min(left[u], right[v])
        greedy += take
        left[u] -= take
        right[v] -= take
    assert greedy == 1 < x.cost
    return dict(
        discounts={"funded": a.funding.cost, "altered_rent": reverse_cost},
        matching={"greedy": greedy, "cover": x.cost},
    )


if __name__ == "__main__":
    results = dict(
        cyclic=[cyclic(k, b, steps) for k in [1, 2, 3] for b, steps in [(4, 12), (32, 192)]],
        streams={
            str(s): [deterministic_stream(64, i, s) for i in range(1, 9)] for s in [1, 2, 4, 8]
        },
        ablation=ablation(),
    )
    print(json.dumps(results, indent=2, sort_keys=True))
