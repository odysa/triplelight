"""Blind chronological scheduling from a fixed demand table, without graph advice."""
from dataclasses import dataclass
from itertools import product

from ..oracle.graph import LimitExceeded
from ..oracle.replay import verdict
from .spokes import Seed


@dataclass
class Counters:
    rounds: int = 0
    events: int = 0
    edges: int = 0
    visits: int = 0
    probes: int = 0
    live: int = 0
    citation_miss: int = 0
    citation_no: int = 0
    citation_yes: int = 0
    max_depth: int = 0
    max_scc: int = 0
    max_roots: int = 0
    cycle_rounds: int = 0
    scc_members: int = 0
    sealed: int = 0
    relayed: int = 0
    rect_yes: int = 0
    rect_no: int = 0


_RESTART = object()


def _preflight(f, r, index, answers, stats, possible, old):
    ordinary = verdict(f, r, not f.arrived.isdisjoint(r.arrived))
    if ordinary is not None:
        return ordinary[1], ()
    links = []
    sources, targets = f.first, r.first
    covers = []
    # The seed table is immutable throughout one DFS. Record only
    # unresolved *existing* ordinals, never a table of potential pairs.
    for kind, (left, right, complete) in enumerate((
        (sources, (r.root,), f.complete),
        ((f.root,), targets, r.complete),
        (sources, targets, f.complete and r.complete),
    )):
        m, n = old
        for i, j in product(range(len(left)), range(len(right))):
            if (kind == 0 and i < m) or (kind == 1 and j < n) or (kind == 2 and i < m and j < n):
                continue
            pair = left[i], right[j]
            stats.probes += 1
            rank = index.get(pair)
            if rank is None:
                stats.citation_miss += 1
                possible[kind] = False
            elif answers[rank] is None:
                stats.live += 1
                stats.citation_miss += 1
                links.append(rank)
                possible[kind] = False
            elif answers[rank]:
                stats.citation_yes += 1
                stats.relayed += 1
                stats.rect_yes += kind == 2
                return True, ()
            else:
                stats.citation_no += 1
        covers.append(complete and possible[kind])
    if any(covers):
        stats.sealed += 1
        stats.rect_no += not any(covers[:2])
        return False, ()
    return None, links


def _explore(start, inspect):
    """Iterative Tarjan. All discovered vertices are active until the first pop."""
    vertices = []
    number = {}
    low = {}
    stack = []

    def enter(v):
        proof, arcs = inspect(v, len(stack)+1)
        if proof is not None:
            return v, proof
        number[v] = low[v] = len(vertices)
        vertices.append(v)
        stack.append((v, iter(arcs)))
        return None

    solved = enter(start)
    while solved is None:
        v, arcs = stack[-1]
        w = next(arcs, None)
        if w is not None:
            if w in number:
                low[v] = min(low[v], number[w])
            else:
                solved = enter(w)
        elif low[v] == number[v]:
            return None, vertices[number[v]:][::-1]
        else:
            stack.pop()
            parent = stack[-1][0]
            low[parent] = min(low[parent], low[v])
    return solved, ()


def run(graph, rows, plus, inverse, width, *, charge=None, finance=None, solo=False, cycle=None,
        limit=2_000_000, visits=8_000_000):
    """Answers are inserted in proof order. The caller replays its original rows."""
    if type(width) is not int or width < 1:
        raise ValueError("expected a positive integral width")
    if any(type(v) is not int or v < 0 for v in (limit, visits)):
        raise ValueError("expected nonnegative sink limits")
    if finance is not None and charge is not None:
        raise ValueError("unit-cost token rows require unconditional progress")
    demands = list(dict.fromkeys(rows))
    index = {pair: i for i, pair in enumerate(demands)}
    answers = [None] * len(demands)
    result = {}
    a, b = graph.orient(inverse)
    sources, targets = {}, {}
    stats = Counters()

    def inspect(i, depth):
        stats.visits += 1
        if stats.visits > visits:
            raise LimitExceeded("spoke_visits")
        stats.max_depth = max(stats.max_depth, depth)
        s, t = demands[i]
        free = graph.free(s, t, plus)
        if free is not None:
            return free, ()
        if s not in sources:
            sources[s] = Seed(s, a)
        if t not in targets:
            targets[t] = Seed(t, b)
        f, r = sources[s], targets[t]
        possible, old = [True]*3, (0, 0)
        proof, links = _preflight(f, r, index, answers, stats, possible, old)
        if not solo or proof is not None or links:
            return proof, links
        # This vertex itself remains a sink until its first unresolved contact.
        while True:
            old = len(f.first), len(r.first)
            advance((i,))
            proof, links = _preflight(f, r, index, answers, stats, possible, old)
            if proof is not None:
                return proof, ()
            if links:
                return _RESTART, ()

    def advance(sink):
        anchor = cycle is not None and cycle.representative(sink, stats)
        roots = {}
        for i in (sink[-1],) if anchor else sink:
            s, t = demands[i]
            roots["f", s] = sources[s]
            roots["r", t] = targets[t]
        selected = roots.keys() if finance is None else finance(roots)
        if not selected:
            raise ArithmeticError("an unresolved component made no progress")
        if stats.events + len(selected) > limit:
            raise LimitExceeded("sink_events")
        if charge is not None and not anchor:
            charge(tuple(sink), tuple((role, v, cursor.length+1) for (role, v), cursor in roots.items()))
        stats.rounds += 1
        stats.events += len(selected)
        stats.cycle_rounds += len(sink) > 1
        stats.scc_members += len(sink)
        stats.max_scc = max(stats.max_scc, len(sink))
        stats.max_roots = max(stats.max_roots, len(roots))
        if cycle is not None:
            cycle.record(anchor, roots, selected, stats)
        for key in selected:
            neighbor, _ = roots[key].advance(width)
            stats.edges += neighbor is not None

    def settle(i, value):
        for member in (i,) if cycle is None else cycle.recipients(i, value):
            if answers[member] is not None:
                raise ArithmeticError("duplicate verdict")
            answers[member] = result[demands[member]] = value

    start = 0
    while start < len(demands):
        if answers[start] is not None:
            start += 1
            continue
        solved, sink = _explore(start, inspect)
        if solved is None:
            if (cycle is not None and len(sink) > 1
                    and cycle.close(sink, demands, index, answers, sources, targets)):
                for i in reversed(sink):
                    if answers[i] is None:
                        cycle.descent_no += 1
                        settle(i, False)
            else:
                advance(sink)
        else:
            i, value = solved
            if value is not _RESTART:
                settle(i, value)
    min_progress = 2 if finance is None else 1
    if not min_progress*stats.rounds <= stats.events <= stats.max_roots*stats.rounds:
        raise ArithmeticError("invalid exposure charge")
    if stats.probes != stats.citation_miss+stats.citation_no+stats.citation_yes:
        raise ArithmeticError("incorrect number of inspected contacts")
    return stats, result
