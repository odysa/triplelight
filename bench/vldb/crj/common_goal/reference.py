"""Exponential cross-check for tiny graphs. Buy one event at a time."""

from functools import cache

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
