"""Check shortest layers, queue costs, adverse outcomes and exact minimax values."""

from collections import Counter
from hashlib import sha256
import json
from math import lcm

from .game import certify, probabilities, value
from .model import evaluate, require
from .protocol import RESULTS, compact, digest, direct, indexed, registration, show


def verify_game(q, traces):
    f, b, a, c = traces
    for committed in (True, False):
        p = probabilities(q, committed)
        ratio = value(q, committed)
        scale = lcm(*(v.denominator for v in (*p, ratio)))
        i, j, k = (int(x * scale) for x in p)
        limit = int(ratio * scale)
        for u, v, w, z in zip(f.passes, b.passes, a.passes, c.passes, strict=True):
            require(i * u + j * w + k * z <= limit * min(u, v, w, z), "mixed bound")


def matrix():
    counts, regressions = Counter(), Counter()
    trace = sha256()
    for graph, seeds in direct():
        rows = evaluate(graph, seeds)
        verify_game(len(seeds), rows)
        counts[(len(graph), len(seeds))] += 1
        trace.update(compact([(r.order, r.reached, r.first, r.depth) for r in rows]) + b"\n")
        f, b, a, c = rows
        for name, left, right in [
            ("fifo_above_barrier", f, b),
            ("closed_above_fifo", a, f),
            ("barrier_above_fifo", b, f),
            ("barrier_above_closed_barrier", b, c),
            ("closed_barrier_above_barrier", c, b),
            ("fifo_above_closed_fifo", f, a),
        ]:
            regressions[name] += int(left.seeks > right.seeks)
    return dict(
        graphs=sum(counts.values()),
        by_size={f"{n}/{q}": v for (n, q), v in counts.items()},
        higher_logical_seeks=regressions,
        digest=trace.hexdigest(),
    )


def witnesses():
    shared, initial = {}, {}
    count = 0
    sequence = sha256()
    for ticket, (graph, seeds, target) in indexed():
        q, leaves, case = ticket
        require(all(tuple(sorted(set(row))) == row for row in graph), "unsorted posting")
        obs = (len(graph), sum(map(len, graph)), tuple(graph[s] for s in seeds))
        if case in ("fan", "chain", "split"):
            require(shared.setdefault((q, leaves), obs) == obs, "distinguishable seed postings")
        traces = evaluate(graph, seeds)
        verify_game(q, traces)
        expected = dict(
            fan=[q, 2, q, 2],
            chain=[1, q, 1, q],
            split=[2, q, q - 1, q],
            earliest=[q - 1, q, 1, q],
            reverse=[q, q, 1, 1],
            failed=[1, 3, 1, 3],
        )[case]
        actual = [r.passes[target] for r in traces]
        require(actual == expected, f"adversary mismatch {ticket}: {actual}")
        prices = [r.seeks for r in traces]
        if leaves:
            prior = initial[(q, case)]
            require(
                [u + 2 * leaves * p for u, p in zip(prior, actual, strict=True)] == prices,
                "terminal sink charges",
            )
        else:
            initial[(q, case)] = prices
        sequence.update(compact((ticket, actual, prices, [digest(r.order) for r in traces])) + b"\n")
        count += 1
    return dict(instances=count, shared_rosters=len(shared), digest=sequence.hexdigest())


def run():
    raw = json.loads((RESULTS / "protocol.json").read_bytes())
    require(raw == registration(), "changed roster")
    laws = [(q, committed, certify(q, committed)) for q in range(1, 129) for committed in (True, False)]
    selected = {
        f"{q}/{'closed' if committed else 'precommit'}": w
        for q, committed, w in laws
        if q in (2, 3, 4, 5, 16, 32)
    }
    cases = matrix()
    adverse = witnesses()
    require(
        cases["graphs"] == raw["direct"] and adverse["instances"] == raw["witnesses"], "wrong denominator"
    )
    return dict(
        protocol=digest(raw),
        direct=cases,
        witnesses=adverse,
        laws=len(laws),
        law_hash=digest(laws),
        examples=selected,
    )


if __name__ == "__main__":
    show(run())
