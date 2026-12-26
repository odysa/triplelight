"""Degree-preserving alternatives that differ at disjoint sets of labels."""
from dataclasses import dataclass
from itertools import count, islice, pairwise

from ..oracle.graph import Graph
from .policy import execute
from .pool import gate


@dataclass(frozen=True)
class Instance:
    graph: Graph
    rows: list
    gates: tuple
    tips: tuple


def instance(f, fault=None):
    """Keep complete labels public, including every auxiliary and decoy."""
    if f.short < 4 * f.n - 1 or (fault is not None and (type(fault) is not int or not 0 <= fault < f.n)):
        raise ValueError("expected L >= 4n-1 and a valid fault index")
    labels = count(1)

    def take(size):
        return tuple(islice(labels, size))

    hub = next(labels)
    sources, private, gates, ends, decoys, heads = (take(f.n) for _ in range(6))
    links = [(hub, leaf) for leaf in take(f.h)]
    extra = take((f.short + 1) // 2)
    links.extend(pairwise(extra))
    trunk = take(1 + (f.n * f.forward + f.short) // 2)
    links.extend(pairwise(reversed(trunk)))
    tips = []
    for i in range(f.n):
        links.extend(((sources[i], hub), (sources[i], private[i]), (private[i], gates[i]),
                      (heads[i], extra[0])))
        j = i + 1
        splice = (gate(f, j) - 1) // 2
        tail = take(2 * (f.n - j) + 1)
        links.extend(pairwise(tail))
        tips.append(tail[-1])
        spare = next(labels)
        if i == fault:
            links.extend(((gates[i], heads[i]), (decoys[i], ends[i]),
                          (tail[-1], trunk[splice]), (trunk[splice + 1], spare)))
            links.remove((trunk[splice + 1], trunk[splice]))
        else:
            links.extend(((gates[i], ends[i]), (decoys[i], heads[i]), (tail[-1], spare)))
    graph = Graph(range(1, next(labels)), links)
    return Instance(graph, [(s, trunk[0]) for s in sources], gates, tuple(tips))


def _control(f, action, hint, tips, deliver):
    if any(hint(i) for i in action.hints):
        deliver(f.n, f.short)
        return
    paid = 0
    for j in range(1, action.reverse + 1):
        rank = gate(f, j)
        vertex, _ = deliver(f.n, rank - paid)
        paid = rank
        if vertex == tips[j - 1]:
            deliver(f.n, f.short - paid)
            return
    for i in action.order:
        if deliver(i, f.gate)[1] > 0:
            deliver(f.n, f.short - paid)
            return
    tested = set(action.order)
    for i in range(f.n):
        deliver(i, 2 if i in tested else f.forward)


def run(f, data, b, action):
    """Block the controller from all adjacency access except its b hints."""
    order = (*range(action.reverse), *action.hints, *action.order)
    if len(action.hints) != b or sorted(order) != list(range(f.n)):
        raise ValueError("invalid schedule")
    degrees = {v: len(data.graph.forward.get(v, ())) for v in data.graph.nodes}

    def hint(i):
        # One outgoing list, then only a degree from the public table.
        neighbor, = data.graph.forward[data.gates[i]]
        return degrees[neighbor] > 0

    def controller(deliver):
        _control(f, action, hint, data.tips, deliver)
    return execute(data.graph, data.rows, controller)
