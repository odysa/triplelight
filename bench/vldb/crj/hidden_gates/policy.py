"""Causal strategies for the known input family. The controller sees no graph."""
from dataclasses import dataclass

from ..oracle.graph import Cursor
from .game import Arena


def _control(family, start, deliver):
    """Index n denotes reverse. A non-None start rotates the source order."""
    n = family.n
    if start is None:
        if deliver(n, family.reveal)[1] == 0:
            deliver(n, 2)
            return
        for i in range(n):
            deliver(i, family.forward)
    else:
        for offset in range(n):
            if deliver((start + offset) % n, family.gate)[1] > 0:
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
    """Run the original two controllers using the degree of the final neighbor."""
    if start is not None and (type(start) is not int or not 0 <= start < family.n):
        raise ValueError("invalid rotation")
    return execute(graph, demands, lambda advance: _control(family, start, advance), arena, limit)


def execute(graph, demands, controller, arena=Arena(), limit=None):
    """Expose only the last paid value and its oriented degree to the controller."""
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
            key = ("r" if i == len(demands) else "f", tape.pending[0], previous[i])
            if limit is not None and arena.cost(events + 1, len(cells) + (key not in cells)) > limit:
                raise _Refusal
            events += 1
            value = previous[i] = tape.step()
            if cells.setdefault(key, value) != value:
                raise ArithmeticError("cache hit changed a posting")
        return value, len(tape.adjacency.get(value, ())) if value is not None else None

    try:
        controller(deliver)
    except _Refusal:
        return Trial(events, len(cells), False)
    if not cursors[-1].done and not all(t.done for t in cursors[:-1]):
        raise ArithmeticError("incomplete exhaustion certificate")
    return Trial(events, len(cells), True)
