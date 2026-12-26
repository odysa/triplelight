"""Exponential cross-check for tiny graphs. Buy one event at a time."""

from functools import cache
from math import isqrt

from .sweep import Prefix


def _ordinary(index, source, goal=None):
    """Complete ordinary FIFO, stopping on the first *edge* to a given goal."""
    pending, seen, cells = [source], {source}, []
    for u in pending:
        for v in index.get(u, ()):
            cells.append((u, v))
            if v == goal:
                return cells
            if v not in seen:
                pending.append(v)
                seen.add(v)
        cells.append((u, None))
    return cells


def optimum(batch, meeting, *, interleave=False):
    """Minimize (charged events, opposite prefix) and (distinct events, prefix).

    All positions refer to unpruned lists. A closed vertex costs zero in
    any later cursor. Its cells were all purchased before publication.
    Interleaving even permits a partial list to use a new certificate.
    """
    forward = [_ordinary(batch.forward, x, batch.goal) for x in batch.roots]
    reverse = _ordinary(batch.opposite, batch.goal)
    closure = {}
    cells = set()
    for i, (root, tape) in enumerate(zip(batch.roots, forward)):
        cells.update(tape)
        if tape[-1][1] is None and root != batch.goal:
            closure[i] = {u for u, _ in tape}

    @cache
    def solve(r, positions):
        if r == len(reverse):
            return (0, r), (0, r), 0
        reached = {v for _, v in reverse[:r] if v is not None}
        paid, covered = set(), set()
        for i, pos in enumerate(positions):
            paid.update(forward[i][:pos])
            if i in closure and pos == len(forward[i]):
                covered.update(closure[i])

        choices = []
        for i, pos in enumerate(positions):
            if pos == len(forward[i]) or batch.roots[i] in reached:
                continue
            if meeting and any(v in reached for _, v in forward[i][:pos]):
                continue
            event = forward[i][pos]
            advanced = positions[:i] + (pos + 1,) + positions[i + 1:]
            if event[0] in covered:
                # A free advance can only make more completed evidence available.
                return solve(r, advanced)
            choices.append((event, advanced))
            if not interleave:
                break
        if not choices:
            return (0, r), (0, r), 0

        (c, rc), (d, rd), _ = solve(r + 1, positions)
        charged, distinct = (c + 1, rc), (d + 1, rd)
        solo = []
        for event, advanced in choices:
            (c, rc), (d, rd), without_opposite = solve(r, advanced)
            charged = min(charged, (c + 1, rc))
            distinct = min(distinct, (d + int(event not in paid), rd))
            solo.append(1 + without_opposite)
        return charged, distinct, min(solo)

    fixed, distinct, solo = solve(0, (0,) * len(forward))
    solve.cache_clear()
    return Prefix(*fixed, solo), Prefix(*distinct, len(cells))


def product_counts(batch, meeting, *, capped, streaming=False, trace=None):
    """Reconstruct (f, U, R) from ordinary tapes and integer target ranks.

    A target can advance by several positions on a first cell after many
    repeats. A physical step still buys at most one opposite delivery.
    """
    if streaming and not (meeting and capped):
        raise ValueError("streaming requires capped Product with meetings")
    reverse = _ordinary(batch.opposite, batch.goal)
    arrived, covered, paid = set(), set(), set()
    sources = set()
    f = r = 0
    for root in batch.roots:
        if root in arrived:
            continue
        tape = _ordinary(batch.forward, root, batch.goal)
        reached = set()
        for node, y in tape:
            if node in covered:
                continue
            f += 1
            sources.add(root)
            paid.add((node, y))
            if y is not None:
                reached.add(y)
            u = len(paid)
            # Least k with k(k+1) >= f*u. Use output cells instead of
            # per-posting high-water marks to count distinct deliveries.
            target = (1 + isqrt(4 * f * u - 1)) // 2
            if capped:
                count = len(sources) if streaming else len(batch.roots)
                target = min(target, isqrt(count * u * u))
            opposite = None
            if r < target:
                opposite = reverse[r]
                _, x = opposite
                r += 1
                if x is not None:
                    arrived.add(x)
            if trace is not None:
                cells = ((node, y), opposite)
                trace.append((root, len(sources), u, r, cells[::-1] if batch.reverse else cells))
            if r == len(reverse):
                return f, u, r
            if y == batch.goal or root in arrived or (meeting and reached & arrived):
                break
        else:
            if root != batch.goal:
                covered.update(u for u, _ in tape)
    return f, len(paid), r
