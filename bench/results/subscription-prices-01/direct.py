"""Check a tiny signed-load obstruction by outgoing-stay dynamic programming.

After each cohort event, the state records which future hits have been
purchased and the parity vector from those purchases. Never read starts.
"""

from itertools import product


def insert(tab, state, record):
    if state not in tab or tab[state] > record:
        tab[state] = record


def rates(p, z, weights, groups):
    assert len(groups) <= 2 and len(weights) <= 3
    assert all(type(k) is int and 0 <= k < len(z) for k in weights)
    assert all(type(v) is int and v in (-1, 1) for v in weights.values())
    assert all(v < 0 or z[k] > 0 for k, v in weights.items())
    alarms = [0] * len(z)
    for j, group in enumerate(groups):
        assert len(group) <= 2
        for t in group:
            assert type(t) is int and 0 <= t < len(z)
            alarms[t] ^= 1 << j
    prefix = [(0, 0, 0)]
    for t, price in enumerate(z):
        charge, output, mask = prefix[-1]
        prefix.append((charge + price, output + weights.get(t, 0), mask ^ alarms[t]))
    costs = {}
    for src, dst in p.after.items():
        # Bill a whole interval at the source using the aggregate on
        # [source batch, destination batch). No cut-by-interval matrix.
        cut0, reward0, parity0 = prefix[p.items[src][0]]
        cut1, reward1, parity1 = prefix[p.items[dst][0]]
        fee = cut1 - cut0 + 8 * (dst in p.taxed)
        costs[src] = (fee, reward1 - reward0, parity1 ^ parity0)
    return alarms, costs


def path(p, paid, costs, start):
    scores = {(0, 0): (start, 0)}
    for cohort in p.cohorts:
        for t, requests in cohort.items():
            required = sum(1 << b for b in requests)
            uncovered = sum(1 << b for b in requests if (t, b) not in paid)
            options = [b for b, src in requests.items() if src in p.after]
            step = {}
            for actions in product((0, 1), repeat=len(options)):
                keep = bill = reward = flip = 0
                for b, take in zip(options, actions, strict=True):
                    if take:
                        keep |= 1 << b
                        fee, bonus, odd = costs[requests[b]]
                        bill += fee
                        reward += bonus
                        flip ^= odd
                for (old, tag), (value, penalty) in scores.items():
                    rent = min(p.h + 1, 2 * (uncovered & ~old).bit_count())
                    writes = (keep & ~old).bit_count()
                    new = (old & ~required) | keep
                    key = (new, tag ^ flip)
                    insert(
                        step,
                        key,
                        (value + bill + 8 * (rent + writes), penalty - reward),
                    )
            scores = step
        assert all(state == 0 for state, _ in scores)
    return {parity: pair for (_, parity), pair in scores.items()}


def project(p, z, weights, groups):
    """Return priced cost, necessary reward, and best attainable reward.

    None for the reward means the required parity is impossible at that cost.
    """
    assert len(z) == len(p.batches) and all(type(q) is int and q >= 0 for q in z)
    alarms, costs = rates(p, z, weights, groups)
    # Dominated row scans can always be replaced by singletons.
    assert len(p.rows) <= 12
    ledger = {}
    for flags in product([0, 1], repeat=len(p.rows)):
        paid = {r for r, f in zip(p.rows, flags, strict=True) if f}
        start = 8 * (p.w + 1) * len(paid) - p.slots * sum(z)
        for key, value in path(p, paid, costs, start).items():
            insert(ledger, key, value)
    lower = min(v for v, _ in ledger.values())
    best = {k: -penalty for k, (v, penalty) in ledger.items() if v == lower}
    needed = 0
    for t, key in enumerate(alarms):
        if p.slots % 2:
            needed ^= key
        # Add the slack term to make each capacity an equality. Only
        # zero-price cuts can have slack. The cheapest representative
        # of each parity is 0 or 1 since its reward is nonpositive.
        if not z[t] and key:
            for tag, value in best.copy().items():
                alt = tag ^ key
                offer = value + weights.get(t, 0)
                best[alt] = max(best.get(alt, offer), offer)
    return lower, p.slots * sum(weights.values()), best.get(needed)


def excludes(required, best):
    return best is None or best < required
