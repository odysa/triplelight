"""Exact factorization and cost certificates for the return relation."""

import json
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256

from .model import require, seed_masks
from .paid import pilot
from .pivot_plan import PUBLIC, registration, roster
from .protocol import compact, digest, direct, show


def positions(bits):
    while bits:
        yield (bits & -bits).bit_length() - 1
        bits &= bits - 1


def product(relation, mask):
    value = 0
    for i in positions(mask):
        value |= relation[i]
    return value


def restricted(columns, allowed, through):
    # Snapshot each stage to avoid relying on the native in-place recurrence.
    for k in positions(through):
        columns = tuple(
            bits | columns[k] if allowed >> i & 1 and bits >> k & 1 else bits
            for i, bits in enumerate(columns)
        )
    return columns


@dataclass(frozen=True)
class Cost:
    r: int
    c: int
    e: int
    s: int
    n: int

    @property
    def heads(self):
        return self.r * self.r + self.s + self.n

    @property
    def returns(self):
        return self.r * self.c + self.e + self.s + self.n

    def pick(self):
        r, c = self.r, self.c
        if c >= r - 1:
            return "heads", 1
        if 2 * c <= r - 1:
            return "returns", 1
        return ("heads" if r * (r - c) <= self.e else "returns"), r + 1


def geometry(graph, seeds, start):
    t = start.reactivated
    middle = t & start.returned
    initial = start.sent
    backward = tuple(start.queue.get(s, 0) for s in seeds)
    combined = tuple(a | b for a, b in zip(initial, backward, strict=True))
    for i, p in enumerate(initial):
        require(product(initial, p) == p, "forward transitivity")
        require(product(initial, backward[i]) & ~combined[i] == 0, "return composition")
    columns = restricted(combined, t, t)
    returns = restricted(backward, t, middle)
    actual = seed_masks(graph, seeds, True)
    e = s = n = 0
    for i, seed in enumerate(seeds):
        mask = initial[i] & t
        if t >> i & 1:
            e += mask.bit_count()
            left = columns[i]
        else:
            s += mask.bit_count()
            left = initial[i] | product(columns, mask)
        right = initial[i] | product(returns, mask)
        require(left == right == actual[seed], "incorrect source column")
    front = {}
    for u in seeds:
        for v in graph[u]:
            if not actual[v]:
                front[v] = front.get(v, 0) | actual[u]
    for v, bits in start.queue.items():
        if actual[v]:
            continue
        mask = bits & t
        n += mask.bit_count()
        require(
            (bits | product(columns, mask)) == (bits | product(returns, mask)) == front.pop(v),
            "wrong frontier",
        )
    require(not front, "frontier missing")
    g = Cost(t.bit_count(), middle.bit_count(), e, s, n)
    if start.close and len(seeds) > 1:
        certify(len(seeds), g)
    return g


def certify(q, g):
    r, c, e = g.r, g.c, g.e
    require(0 < r < q and 0 <= c <= r, "unsupported shape")
    require(r <= e <= r * (r + 1) // 2 and (c < r or 2 * e < r * (r + 1)), "impossible incidence")
    policy, fee = g.pick()
    chosen = g.heads if policy == "heads" else g.returns
    require(chosen == min(g.heads, g.returns), "selection failure")
    require(g.heads <= q * r + g.n and chosen + fee <= q * q + g.n, "probe regression")
    require(g.heads - g.returns <= r * (min(r, (q + 1) // 2) - 1), "heads loss")
    require(g.returns - g.heads <= r * (r + 1) // 2 - 1, "returns loss")


def tiny():
    stamps = sha256()
    count = closed = 0
    for graph, seeds in direct():
        profile = pilot(graph, seeds)
        g = geometry(graph, seeds, profile)
        stamps.update(compact((profile.close, vars(g))) + b"\n")
        closed += int(len(seeds) > 1 and profile.close)
        count += 1
    return dict(orders=count, activated=closed, sha256=stamps.hexdigest())


def cases():
    count = Counter()
    hash_ = sha256()
    for ticket, (graph, seeds, _) in roster():
        q = len(seeds)
        state = pilot(graph, seeds)
        g = geometry(graph, seeds, state)
        if ticket[0] != "prior":
            name, _, r = ticket
            require(state.close and r == g.r, "not active")
            if name == "saturated":
                require(g.heads == q * r + g.n, "not saturated")
            elif name == "heads":
                require(g.heads - g.returns == r * (min(r, (q + 1) // 2) - 1), "heads not tight")
            else:
                require(g.returns - g.heads == r * (r + 1) // 2 - 1, "returns not tight")
        count["graphs"] += 1
        if state.close:
            policy, fee = g.pick()
            count[policy] += 1
            count["counted"] += int(fee > 1)
        else:
            count["skipped"] += 1
        hash_.update(compact((ticket, state.close, vars(g))) + b"\n")
    return dict(**count, sha256=hash_.hexdigest())


def run():
    spec = json.loads((PUBLIC / "protocol.json").read_bytes())
    require(spec == registration(), "different roster")
    return dict(protocol=digest(spec), tiny=tiny(), cases=cases())


if __name__ == "__main__":
    show(run())
