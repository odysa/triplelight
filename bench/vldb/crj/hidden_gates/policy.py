"""Causal strategies for the known input family. The controller sees no graph."""
from dataclasses import dataclass

from ..oracle.graph import Cursor
from .game import Arena


def _control(family, start, deliver):
    """Index n denotes reverse. A non-None start rotates the source order."""
    n = family.n
    if start is None:
        if deliver(n, family.reveal) == 0:
            deliver(n, 2)
            return
        for i in range(n):
            deliver(i, family.forward)
    else:
        for offset in range(n):
            if deliver((start + offset) % n, family.gate) > 0:
                deliver(n, family.short)
                return
        for i in range(n):
            deliver(i, 2)


@dataclass(frozen=True)
class Trial:
    events: int
    cells: int
    complete: bool


class _Refusal(Exception):
    pass


def run(family, graph, demands, start, arena=Arena(), limit=None):
    """Expose just the queried vertex degree at the end of each paid block."""
    if start is not None and (type(start) is not int or not 0 <= start < family.n):
        raise ValueError("invalid rotation")
    if limit is not None and (type(limit) is not int or limit < 0):
        raise ValueError("invalid arena limit")
    cursors = [Cursor(s, graph.forward) for s, _ in demands]
    cursors.append(Cursor(demands[0][1], graph.reverse))
    previous = [None] * len(cursors)
    events, cells = 0, {}

    def deliver(i, amount):
        nonlocal events
        tape = cursors[i]
        for _ in range(amount):
            key = ("r" if i == family.n else "f", tape.pending[0], previous[i])
            if limit is not None and arena.cost(events + 1, len(cells) + (key not in cells)) > limit:
                raise _Refusal
            events += 1
            value = previous[i] = tape.step()
            if cells.setdefault(key, value) != value:
                raise ArithmeticError("cache hit changed a posting")
        return len(tape.adjacency.get(value, ())) if value is not None else None

    try:
        _control(family, start, deliver)
    except _Refusal:
        return Trial(events, len(cells), False)
    if not cursors[-1].done and not all(t.done for t in cursors[:-1]):
        raise ArithmeticError("incomplete exhaustion certificate")
    return Trial(events, len(cells), True)
