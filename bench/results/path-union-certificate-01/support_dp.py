"""Optimal certificates from physical rows and the actual required projected coordinates.

rows[x][a] is an ordered tuple of target integers. Empty arm rows are allowed.
Every subject has some outgoing edge in the union. All such subjects and all
targets in the union are the promised supports. The projection is their
intersection. required[x] lists its relevant target IDs (order immaterial).
Only cold aggregate supports are handled.
"""

from bisect import bisect_left


def select_columns(columns, events, first_saving, below):
    """Minimum cost sequence of selected columns. Keep the last two distinct owners."""
    # Entries are last selected index and most recent earlier index of different owner.
    # Each path mask uses one bit per optional column.
    state = {(-1, -1): (0, 0)}
    for j, (target, owner) in enumerate(columns):
        here = []
        for x, left, right, delta in events:
            if (left < target < right and owner != x) or (
                delta < 0 and right == target and owner == x
            ):
                here.append((x, left, delta))
        new = state.copy()
        for (i, h), (cost, mask) in state.items():
            cost -= first_saving if i == -1 else 0
            for x, left, delta in here:
                last = i if i == -1 or columns[i][1] != x else h
                previous = below if last == -1 else columns[last][0]
                if previous <= left:
                    cost += delta
            second = i if i == -1 or columns[i][1] != owner else h
            key = (j, second)
            choice = cost, mask | (1 << j)
            if key not in new or choice < new[key]:
                new[key] = choice
        state = new
    cost, mask = min(state.values())
    return cost, {v for j, (v, _) in enumerate(columns) if mask >> j & 1}


def solve(rows, required):
    """Return one optimum as a tuple of (subject, arm index, bound)."""
    union = {x: set().union(*arms) for x, arms in rows.items()}
    objects = sorted(set().union(*union.values()))
    domain = set(rows).intersection(objects)
    if len(domain) < 2 or not all(union.values()) or len({len(v) for v in rows.values()}) != 1:
        raise ValueError("expected a common arm count, exact source support and at least two candidates")
    below, above = objects[0] - 1, objects[-1] + 1
    negative, positive = {}, set()
    for x in rows:
        known = set(required.get(x, ()))
        if known and (x not in domain or not known.issubset(domain)):
            raise ValueError("required coordinate outside the projection")
        negative[x] = known - union[x]
        positive.update((x, p) for p in known & union[x])

    def gaps(absences):
        plan = {}
        for x, targets in absences.items():
            for pos in targets:
                for a, arm in enumerate(rows[x]):
                    j = bisect_left(arm, pos)
                    key = x, a, arm[j] if j < len(arm) else above
                    plan[key] = min(plan.get(key, pos), pos)
        return plan

    base = gaps(negative)
    extra = positive - {(x, y) for x, a, y in base}
    columns = sorted((p, x) for x, p in extra if sum(p in outgoing for outgoing in union.values()) == 1)
    special = {x for x, p in extra if p == objects[0] and union[x] == {p}}
    always = sum(bool(negative[x]) for x in special)

    # Each unoccupied gap costs one on its first activation. A single hit may
    # be witnessed from several arms, so coalesce their intervals by right end.
    events, earliest = [], {}
    for x, arms in rows.items():
        for a, arm in enumerate(arms):
            left = below
            for right in (*arm, above):
                if (x, a, right) not in base:
                    events.append((x, left, right, 1))
                if x not in special and (x, right) in extra:
                    key = x, right
                    earliest[key] = min(earliest.get(key, left), left)
                left = right
    events.extend((x, left, p, -1) for (x, p), left in earliest.items())
    change, chosen = select_columns(columns, events, len(special) - always, below)
    expected = len(base) + len(extra) - always + change

    # Produce the actual successful certificate, including earlier starts
    # to exclude every higher object at an eligible singleton source.
    augmented = {x: missing | (chosen - union[x]) for x, missing in negative.items()}
    plan = gaps(augmented)
    probes = [(x, a, objects[1] if x in special else start) for (x, a, _), start in plan.items()]
    seen = {(x, end) for x, _, end in plan}
    for x, p in extra - seen:
        if p in chosen or (x in special and augmented[x]):
            continue
        arm = next(i for i, targets in enumerate(rows[x]) if p in targets)
        probes.append((x, arm, p))
    if len(probes) != expected:
        raise AssertionError("dynamic program and constructed plan disagree")
    return tuple(sorted(probes))
