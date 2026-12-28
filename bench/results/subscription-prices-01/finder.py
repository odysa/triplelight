"""Find a short occupancy obstruction from local optimum faces.

These are sufficient tests. They need not find a proof. A different checker
re-evaluates every proposed obstruction on all optimum trajectories.
"""

from itertools import combinations

from compact import matrix


def odd_groups(load):
    return frozenset(k for k, v in load.items() if v % 2)


def propose(rows, cap, implies, paid):
    # Two exact rows with the same odd variables require the same parity.
    seen = {}
    known = {}
    for t in paid:
        row = odd_groups(rows[t])
        if not row and cap[t] % 2:
            yield {}, [[t]]
        if row in seen and (cap[seen[row]] - cap[t]) % 2:
            yield {}, [[seen[row], t]]
        seen.setdefault(row, t)
        if len(row) == 1:
            key = next(iter(row))
            known.setdefault(key, (cap[t] % 2, t))

    # A lone odd coefficient in an equality determines its binary variable.
    # Subtract pinned values, then round each all-even upper budget down.
    reduced = [{k: w for k, w in r.items() if k not in known} for r in rows]
    limit = [
        b - sum(v * known[k][0] for k, v in r.items() if k in known)
        for r, b in zip(rows, cap, strict=True)
    ]
    even = {j for j, b in enumerate(limit) if b % 2 and not odd_groups(reduced[j])}
    for j in even:
        limit[j] -= 1

    for target in paid:
        want = reduced[target]
        triggers = {k: {k} for k in want}
        for x, y in implies:
            if x in want:
                triggers[x].add(y)
        slack = sum(want.values()) - limit[target]
        useful = []
        for j, other in enumerate(reduced):
            if j == target:
                continue
            hit = sum(
                min(q, sum(other.get(i, 0) for i in triggers[k])) for k, q in want.items()
            )
            if hit > limit[j]:
                useful.append((j, hit - limit[j]))
        useful.sort(key=lambda pair: -pair[1])

        # Aggregate at most two rows against the priced equality. Repeated
        # triggers make the overlap screen optimistic. The exact signed
        # expression is checked before emitting a candidate.
        for choices in (0, 1, 2):
            for group in combinations(useful, choices):
                if sum(score for _, score in group) <= slack:
                    continue
                weights = {target: 1, **{t: -1 for t, _ in group}}
                diff = {}
                for t, sign in weights.items():
                    for key, size in reduced[t].items():
                        diff[key] = diff.get(key, 0) + sign * size
                for x, y in sorted(implies):
                    if diff.get(x, 0) > 0 > diff.get(y, 0):
                        amount = min(diff[x], -diff[y])
                        # x <= y, so shifting positive weight to y gives an upper bound.
                        diff[x] -= amount
                        diff[y] += amount
                goal = sum(sign * limit[t] for t, sign in weights.items())
                if sum(max(0, value) for value in diff.values()) >= goal:
                    continue
                tags = {known[k][1] for t in weights for k in rows[t] if k in known}
                tags.update(t for t in weights if t in even)
                if len(tags) <= 2:
                    yield weights, [[j] for j in sorted(tags)]


def search(p, z, profile):
    paid = [i for i, v in enumerate(z) if v]
    return propose(*matrix(p, profile), paid)
