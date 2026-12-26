"""Check every directed graph, goal and ordered nonempty subset on 1–3 labels."""

from collections import Counter
from itertools import combinations, permutations, product
from math import isqrt

from .oracle import analyze, prepare
from .reference import optimum, product_counts
from .sweep import Prefix


def _check(ok, what):
    if not ok:
        raise ArithmeticError(what)


def within_factor(work, optimum, m):
    """Exact comparison with (1 + sqrt(m))*optimum, including zero optima."""
    return work >= optimum and (work - optimum)**2 <= m * optimum**2


def _ordered(batch, meeting, truth):
    tape = [] if meeting else None
    result = analyze(batch, meeting, streaming_trace=tape)
    _check(result.accepted == truth, "reachability or duplicate replay")
    p = result.prices
    _check((p.fixed, p.distinct) == optimum(batch, meeting), "serial dynamic program")
    n = len(batch.roots)
    factor = 2 + isqrt(max(0, n - 1))
    _check(p.fixed.events <= result.paired.events <= 2 * p.fixed.events, "paired price")
    _check(p.distinct.events <= result.funded.distinct <= 2 * p.distinct.events,
           "funded distinct price")
    _check(result.funded.events <= (n + 1) * p.distinct.events, "funded charges")
    _check(result.balanced.events <= factor * p.fixed.events and
           result.balanced.distinct <= factor * p.distinct.events, "balanced price")
    for capped, w in ((False, result.product), (True, result.capped_product)):
        _check((w.selected, w.unique_selected, w.opposite) ==
               product_counts(batch, meeting, capped=capped), "product rank replay")
    w = result.capped_product
    if meeting:
        _check(within_factor(w.events, p.fixed.events, n), "capped product charged bound")
    _check(within_factor(w.distinct, p.distinct.events, n), "capped product distinct bound")
    if meeting:
        _streaming(batch, result, tape)
    return result


def _streaming(batch, result, tape):
    shadow = []
    counts = product_counts(batch, True, capped=True, streaming=True, trace=shadow)
    w = result.streaming_product
    _check(tape == shadow, "streaming delivery sequence")
    _check(all(u <= r and r*r <= paid*u*u for _, paid, u, r, _ in tape),
           "streaming prefix cap")
    _check((w.selected, w.unique_selected, w.opposite) == counts, "streaming rank replay")
    m = len({row[0] for row in shadow})
    _check(w.paid_roots == m, "streaming paid root count")
    _check(within_factor(w.events, result.prices.fixed.events, m), "streaming charged bound")
    _check(within_factor(w.distinct, result.prices.distinct.events, m), "streaming distinct bound")


def _orders(edges, goal, subset, plus, reachable, counts):
    fixed = [[], []]
    interleaved = []
    for order in permutations(subset):
        bag = order + order[:1]
        batch = prepare(edges, [(x, goal) for x in bag], plus=plus)
        truth = tuple((x, goal) in reachable for x in bag)
        direct, meeting = (_ordered(batch, mode, truth) for mode in (False, True))
        _check(meeting.paired.events <= direct.paired.events, "paired meeting regression")
        counts["batches"] += 1
        counts["streaming_replays"] += 1
        counts["streaming_bound_checks"] += 2
        counts["streaming_free_pivots"] += len(batch.roots) - meeting.streaming_product.paid_roots
        counts["meeting_reductions"] += meeting.paired.events < direct.paired.events
        for mode, result in enumerate((direct, meeting)):
            counts["serial_checks"] += 1
            counts["product_replays"] += 2
            counts["capped_distinct_checks"] += 1
            counts["capped_meeting_charged_checks"] += mode
            if not mode:
                counts["capped_direct_charged_violations"] += not within_factor(
                    result.capped_product.events, result.prices.fixed.events, len(batch.roots))
            counts["uncapped_distinct_violations"] += not within_factor(
                result.product.distinct, result.prices.distinct.events, len(batch.roots))
            counts["funded_charged_losses"] += result.funded.events > result.paired.events
            fixed[mode].append(result.prices)
            if order == subset:
                # Once per unordered set. The solver chooses any unfinished root.
                interleaved.append(optimum(batch, bool(mode), interleave=True))

    for mode, prices in enumerate(fixed):
        cost, rank = min((p.fixed.events, p.fixed.opposite) for p in prices)
        best = Prefix(cost, rank, min(p.fixed.solo for p in prices))
        distinct = prices[0].distinct
        _check(all((p.reordered, p.distinct) == (best, distinct) for p in prices),
               "permutation optimum or distinct invariance")
        counts["permutation_checks"] += 1
        _check(interleaved[mode] == (best, distinct), "concurrent dynamic program")
        counts["interleaved_checks"] += 1


def verify(n):
    if n not in (1, 2, 3):
        raise ValueError("choose 1, 2 or 3 vertices")
    labels = tuple(range(n))
    arcs = tuple(product(labels, repeat=2))
    counts = Counter()
    for bits in range(1 << len(arcs)):
        edges = [edge for i, edge in enumerate(arcs) if bits >> i & 1]
        counts["graphs"] += 1
        # Positive-length transitive closure, independently of either traversal.
        reach = set(edges)
        for k in labels:
            reach.update({(x, y) for x, y in arcs if (x, k) in reach and (k, y) in reach})
        star = reach | {(x, x) for edge in edges for x in edge}
        for goal, plus, size in product(labels, (False, True), range(1, n + 1)):
            for subset in combinations(labels, size):
                try:
                    _orders(edges, goal, subset, plus, reach if plus else star, counts)
                except ArithmeticError as exc:
                    raise ArithmeticError((edges, goal, subset, plus, str(exc))) from exc
    return dict(counts)
