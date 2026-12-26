"""Tiny independent full-information game tree over actual paid observations."""
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction as F
from functools import cache
from math import prod

from ..oracle.graph import offline
from ..postings.cut import minimum
from ..postings.model import Prices
from .game import completion, ratios


@dataclass(frozen=True)
class World:
    events: int
    cells: int
    words: tuple
    masks: tuple


def reveal(graph, rows, *, meeting=True):
    """Construct full words independently of the policy's Cursor implementation."""
    ordered = [("f", s) for s, _ in rows] + [("r", rows[0][1])]
    tapes, words, masks, bits = {}, [], [], {}
    for side, root in ordered:
        adjacency = graph.forward if side == "f" else graph.reverse
        queue, seen = [root], {root}
        keys, word, history = [], [], [0]
        for v in queue:
            last = None
            for value in (*adjacency.get(v, ()), None):
                key = side, v, last
                keys.append(key)
                history.append(history[-1] | 1 << bits.setdefault(key, len(bits)))
                word.append(value)
                if value is not None and value not in seen:
                    seen.add(value)
                    queue.append(value)
                last = value
        tapes[side, root] = keys
        words.append(tuple(word))
        masks.append(tuple(history))
    batch = offline(graph, rows, True, False)
    if any(batch.decisions.values()):
        raise ValueError("expected disjoint negative instances")
    clauses = batch.meeting if meeting else batch.one_sided
    e = minimum(tapes, clauses, Prices(alpha=0, beta=1)).cost
    u = minimum(tapes, clauses, Prices(alpha=1, beta=0)).cost
    return World(e, u, tuple(words), tuple(masks))


def solve(family, arena, limits):
    """Search all adaptive interleavings. Priors certify the randomized bounds.

    Coordinates are minimum worst deterministic ratio, minimum weighted
    expected loss under the price prior, and maximum weighted successes
    under the separate cap priors. Each objective may pick a different
    action. The policy can condition on the complete observed transcript.
    """
    if family.n > 4 or family.h > 64 or family.short > 96:
        raise ValueError("outside the tiny game domain")
    worlds = [reveal(*family.instance(f)) for f in (None, *range(family.n))]
    if sum(prod(map(len, w.masks)) for w in worlds) > 250_000:
        raise ValueError("tiny game state bound exceeded")
    n = family.n
    mass = ratios(family).reverse_probability
    def prior(k):
        # Below one graph's optimum put all weight on an impossible request.
        for i in (0, 1):
            if arena.cost(worlds[i].events, worlds[i].cells) > k:
                return (1, 0) if i == 0 else (0, 1)
        return n - completion(family, arena, k).ranks, 1

    priors = [prior(k) for k in limits]

    @cache
    def visit(alive, positions):
        sample = worlds[alive[0]]
        done = tuple(k == len(tape) for k, tape in zip(positions, sample.words, strict=True))
        if done[-1] or all(done[:-1]):
            # All demands are negative. Exhaustion is the only proof.
            events, mask = sum(positions), 0
            for k, history in zip(positions, sample.masks, strict=True):
                mask |= history[k]
            cells = mask.bit_count()
            worst = max(max(F(events, worlds[i].events), F(cells, worlds[i].cells)) for i in alive)
            ordinary = 0 in alive
            others = len(alive) - ordinary
            expected = (mass * ordinary * F(cells, worlds[0].cells)
                        + (1 - mass) * others * F(events, n * worlds[1].events))
            paid = arena.cost(events, cells)
            # Charges are monotone. A branch exceeding a cap has zero
            # possible successes and can refuse before the paid step.
            wins = tuple((a * ordinary + b * others) if paid <= cap else 0
                         for (a, b), cap in zip(priors, limits, strict=True))
            return worst, expected, wins

        actions = []
        for role, rank in enumerate(positions):
            if done[role]:
                continue
            groups = defaultdict(list)
            for i in alive:
                tape = worlds[i].words[role]
                groups[tape[rank], rank + 1 == len(tape)].append(i)
            after = (*positions[:role], rank + 1, *positions[role + 1:])
            outcomes = [visit(tuple(group), after) for group in groups.values()]
            actions.append((max(a for a, _, _ in outcomes), sum(b for _, b, _ in outcomes),
                            tuple(map(sum, zip(*(c for _, _, c in outcomes), strict=True)))))
        return (min(a for a, _, _ in actions), min(b for _, b, _ in actions),
                tuple(map(max, zip(*(c for _, _, c in actions), strict=True))))

    worst, expected, wins = visit(tuple(range(n + 1)), (0,) * (n + 1))
    success = tuple(F(count, a + n * b) for count, (a, b) in zip(wins, priors, strict=True))
    states = visit.cache_info().currsize
    visit.cache_clear()
    return worst, expected, success, states
