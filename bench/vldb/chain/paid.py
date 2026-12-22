"""Certificate checks for reversible source choices and the hidden fragments."""

import json
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256

from .model import evaluate, require, seed_masks
from .paid_plan import COPIES, DEEP, PUBLIC, SENTINELS, TAIL, delay, registration
from .protocol import WORLD_WIDTHS, compact, digest, direct, show
from .shadow import WORLDS, build, goal


@dataclass(frozen=True)
class Start:
    sent: tuple
    queue: dict
    returned: int
    reactivated: int

    @property
    def close(self):
        return 2 * (1 + self.returned.bit_count()) > len(self.sent)


def pilot(graph, seeds):
    """Run q ordinary FIFO pops, retaining only their public consequences."""
    queue = {s: 1 << i for i, s in enumerate(seeds)}
    sent = {}
    for s in seeds:
        mask = sent[s] = queue.pop(s)
        for t in graph[s]:
            added = mask & ~sent.get(t, 0)
            if added:
                queue[t] = queue.get(t, 0) | added
    returned = reactivated = 0
    for i, s in enumerate(seeds):
        if s in queue:
            returned |= queue[s]
            reactivated |= 1 << i
    return Start(tuple(sent.values()), queue, returned, reactivated)


def verify_start(graph, seeds, state):
    inferred = [b | state.queue.get(s, 0) for s, b in zip(seeds, state.sent, strict=True)]

    # Fixed point of discovered relations independent of the Rust matrix order.
    def expand(mask):
        bits = mask
        for i, m in enumerate(inferred):
            if mask >> i & 1:
                bits |= m
        return bits

    while inferred != (more := [expand(mask) for mask in inferred]):
        inferred = more
    expected = seed_masks(graph, seeds, True)
    require(inferred == [expected[s] for s in seeds], "aliases inferred incorrectly")
    frontier = {}
    for s in seeds:
        for t in graph[s]:
            if not expected[t]:
                frontier[t] = frontier.get(t, 0) | expected[s]
    actual = [(t, expand(b)) for t, b in state.queue.items() if not expected[t]]
    require(actual == list(frontier.items()), "unstable frontier")


def guarded(graph, seeds):
    start = pilot(graph, seeds)
    verify_start(graph, seeds, start)
    rows = evaluate(graph, seeds)
    f, _, a, _ = rows
    choice = rows[2 if start.close else 0]
    for v in f.order:
        best = min(row.passes[v] for row in rows)
        require(a.first[v] & ~f.first[v] & ~start.returned == 0, "unpriced direct source")
        if a.passes[v] == 1:
            require(f.passes[v] <= 1 + start.returned.bit_count(), "underpriced single pass")
        require(2 * choice.passes[v] <= max(2, len(seeds)) * best, "violated decision ratio")
    return start, rows


def alphabet():
    bill = Counter()
    stamps = sha256()
    for graph, seeds in direct():
        state, rows = guarded(graph, seeds)
        bill["closed" if state.close else "raw"] += 1
        stamps.update(
            compact(
                [
                    state.sent,
                    list(state.queue.items()),
                    state.returned,
                    state.reactivated,
                    rows[2 if state.close else 0].seeks,
                ]
            )
            + b"\n"
        )
    return dict(orders=sum(bill.values()), choices=bill, sha256=stamps.hexdigest())


def delayed():
    bills = Counter()
    stamps = sha256()
    for q in WORLD_WIDTHS:
        for h in range(q - 1):
            graph, seeds, v = delay(q, h)
            state, rows = guarded(graph, seeds)
            observed = [row.passes[v] for row in rows]
            require(
                state.returned.bit_count() == h and observed == [h + 1, h + 2, 1, h + 2],
                "missed sharp delay",
            )
            bills["closed" if state.close else "raw"] += 1
            stamps.update(compact([q, h, observed, state.returned]) + b"\n")
    return dict(cases=sum(bills.values()), choices=bills, sha256=stamps.hexdigest())


def reverse(rows):
    inv = [[] for _ in rows]
    for u, row in enumerate(rows):
        for v in row:
            inv[v].append(u)
    return inv


def locality(base, actual, part, guards):
    require(base.seeds == actual.seeds and base.owner == actual.owner, "label shape")

    def same_rows(a, b):
        for u, (x, y) in enumerate(zip(a, b, strict=True)):
            require(len(x) == len(y), "revealing degree")
            if x == y:
                continue
            if guards:
                require(x[:guards] == y[:guards] and x[-guards:] == y[-guards:], "revealing extrema")
            yield u, x, y

    changed = set()
    for u, x, y in same_rows(base.rows, actual.rows):
        require(actual.owner.get(u) == part and u not in actual.seeds, "wrong forward owner")
        changed.add(u)
    ranks = 0
    for _, x, y in same_rows(reverse(base.rows), reverse(actual.rows)):
        for a, b in zip(x, y, strict=True):
            if a != b:
                require(abs(a - b) == 1 and {a, b} <= changed, "rank crossing")
                ranks += 1
    require(ranks == len(changed) > 0, "changed rank count")
    return ranks


def fragments():
    scans = Counter()
    stamps = sha256()
    for q in DEEP:
        base = build(q, COPIES, TAIL, SENTINELS)
        raw = pilot(base.rows, base.seeds)
        for i in range(COPIES):
            for phase in WORLDS:
                g = build(q, COPIES, TAIL, SENTINELS, i, phase)
                count = locality(base, g, i, SENTINELS)
                state, rows = guarded(g.rows, g.seeds)
                require(state == raw and list(state.queue) == list(raw.queue), "different first scans")
                for v in (g.target, *g.tail):
                    require([r.passes[v] for r in rows] == goal(q, phase), "wrong target or tail")
                scans.update(instances=1, changed_ranks=count, vertices=len(g.rows))
                stamps.update(
                    compact([q, i, phase, count, digest(g.rows), [r.seeks for r in rows]]) + b"\n"
                )
    return dict(**scans, sha256=stamps.hexdigest())


def run():
    spec = json.loads((PUBLIC / "protocol.json").read_bytes())
    require(spec == registration(), "different panel")
    return dict(protocol=digest(spec), tiny=alphabet(), delays=delayed(), fragments=fragments())


if __name__ == "__main__":
    show(run())
