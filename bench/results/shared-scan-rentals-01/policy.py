"""Replay capacity-limited reuse with disclosed integer prices for pair requests."""

from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Plan:
    left: frozenset
    right: frozenset
    singles: frozenset
    credit: tuple
    cost: int


@dataclass(frozen=True)
class Visit:
    state: tuple
    hits: frozenset
    built: frozenset
    rental: Plan
    funding: Plan
    drains: int
    cost: int


def require(condition, message):
    if not condition:
        raise ValueError(message)


def prices(values, minimum=0):
    return all(type(value) is int and value >= minimum for value in values)


def cover(edges, ids, left, right, single):
    """Minimum payment and per-demand dual funding. Parallel pairs are allowed."""
    n = len(edges)
    require(
        n == len(single) and prices(single) and prices(left.values()) and prices(right.values()),
        "nonnegative integral prices required",
    )
    chosen = sorted(ids)
    require(
        len(set(chosen)) == len(chosen) and prices(chosen) and all(i < n for i in chosen),
        "duplicate or invalid request key",
    )
    out, residual = {}, []

    def connect(u, v, cost):
        k = len(residual)
        out.setdefault(u, []).append((v, k))
        out.setdefault(v, []).append((u, k + 1))
        residual.extend((cost, 0))
        return k

    a = {edges[i][0] for i in chosen}
    b = {edges[i][1] for i in chosen}
    require(a <= left.keys() and b <= right.keys(), "missing endpoint price")
    source, sink = "start", "stop"
    for u in sorted(a):
        connect(source, ("L", u), left[u])
    for v in sorted(b):
        connect(("R", v), sink, right[v])
    arcs = {}
    for i in chosen:
        u, v = edges[i]
        arcs[i] = connect(("L", u), ("R", v), single[i])
    while True:
        queue = deque([source])
        parent = {source: None}
        while queue and sink not in parent:
            u = queue.popleft()
            for v, k in out.get(u, ()):
                if residual[k] and v not in parent:
                    parent[v] = (u, k)
                    queue.append(v)
        if sink not in parent:
            break
        path = []
        v = sink
        while v != source:
            v, k = parent[v]
            path.append(k)
        step = min(residual[k] for k in path)
        for k in path:
            residual[k] -= step
            residual[k ^ 1] += step
    lhs = frozenset(u for u in a if ("L", u) not in parent)
    rhs = frozenset(v for v in b if ("R", v) in parent)
    direct = frozenset(i for i in chosen if edges[i][0] not in lhs and edges[i][1] not in rhs)
    x = tuple(residual[arcs[i] ^ 1] if i in arcs else 0 for i in range(n))
    cost = sum(left[u] for u in lhs) + sum(right[v] for v in rhs) + sum(single[i] for i in direct)
    require(sum(x) == cost and all(x[i] == single[i] for i in direct), "primal-dual mismatch")
    return Plan(lhs, rhs, direct, x, cost)


class Policy:
    """Positive balances represent residents. Negative balances reserve space.

    The feasibility predicate must be downward closed and admit all singletons.
    The caller coalesces duplicate demands before each visit.
    """

    def __init__(self, edges, builds, feasible, scale=1):
        self.edges = tuple(edges)
        require(type(scale) is int and scale >= 1, "integer funding scale")
        self.scale = scale
        self.b = tuple(builds)
        self.thresholds = tuple(scale * b for b in self.b)
        self.n = len(self.b)
        self.empty = (0,) * self.n
        self.fits = feasible
        require(len(self.edges) == self.n and self.n > 0 and prices(self.b, 1), "build vector")
        require(
            feasible(frozenset()) and all(feasible(frozenset([i])) for i in range(self.n)),
            "infeasible singleton",
        )

    def _occupied(self, state):
        present = {i for i, v in enumerate(state) if v}
        require(
            len(state) == self.n
            and self.fits(frozenset(present))
            and all(type(v) is int and -b < v <= b for v, b in zip(state, self.thresholds)),
            "state",
        )
        return present

    def maintain(self, state, fees, invalid=()):
        self._occupied(state)
        stale = set(invalid)
        require(
            len(fees) == self.n
            and prices(fees)
            and prices(stale)
            and all(i < self.n for i in stale),
            "maintenance vector",
        )
        updated = list(state)
        cost = 0
        for i, v in enumerate(state):
            if i in stale:
                updated[i] = 0
            elif v > 0:
                if self.scale * fees[i] < v:
                    cost += fees[i]
                    updated[i] -= self.scale * fees[i]
                else:
                    updated[i] = 0
        return tuple(updated), cost

    def _conflict(self, occupied, i):
        keep = occupied | {i}
        for j in sorted(occupied):
            if not self.fits(frozenset(keep - {j})):
                keep.remove(j)
        return keep - {i}

    def serve(self, state, ids, left, right, single):
        occupied = self._occupied(state)
        keys = tuple(ids)
        require(
            len(set(keys)) == len(keys) and prices(keys) and all(i < self.n for i in keys),
            "distinct demand keys required",
        )
        require(
            len(single) == self.n
            and prices(single)
            and all(u <= b for u, b in zip(single, self.b)),
            "direct price exceeds build",
        )
        hits = frozenset(i for i in keys if state[i] > 0)
        pending = set(keys) - hits
        cap = [min(d, b - abs(c)) for d, b, c in zip(single, self.thresholds, state)]
        plan = cover(self.edges, pending, left, right, cap)
        built = set()
        drains = 0
        balances = list(state)
        # Consume discounts before an admission can displace any trial.
        for i in sorted(pending, key=lambda j: (state[j] == 0, j)):
            amount = plan.credit[i]
            while amount and i not in occupied and not self.fits(frozenset(occupied | {i})):
                old = self._conflict(occupied, i)
                delta = min(amount, min(abs(balances[j]) for j in old))
                amount -= delta
                drains += 1
                for j in old:
                    balances[j] += delta if balances[j] < 0 else -delta
                    if not balances[j]:
                        occupied.remove(j)
            if amount:
                occupied.add(i)
                balances[i] -= amount
                require(balances[i] >= -self.thresholds[i], "excess credit")
                if balances[i] == -self.thresholds[i]:
                    balances[i] = self.thresholds[i]
                    built.add(i)  # Serve now, even if the same batch evicts this key.
        rental = cover(self.edges, pending - built, left, right, single)
        require(rental.cost <= plan.cost, "unfunded bypass")
        require(self._occupied(balances) == occupied, "reservation error")
        return Visit(
            tuple(balances),
            hits,
            frozenset(built),
            rental,
            plan,
            drains,
            rental.cost + sum(self.b[i] for i in built),
        )
