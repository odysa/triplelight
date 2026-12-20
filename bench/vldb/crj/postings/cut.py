"""An exact union-cost cut. Only repeated postings need a separate flow vertex."""
from collections import Counter
from dataclasses import dataclass

from ..oracle.cut import _Flow


@dataclass
class Purchase:
    lengths: dict
    cost: int


def value(streams, lengths, prices):
    bought = set()
    for root, length in lengths.items():
        if length > len(streams[root]):
            raise ArithmeticError("plan extends beyond the offered keys")
        bought.update(streams[root][:length])
    return sum(map(prices.cost, bought)) + prices.beta * sum(lengths.values())


def minimum(streams, demands, prices, *, solver=None):
    """Map each clause to one implication, then charge the union of its prefixes."""
    graph = _Flow()
    source, sink = graph.node(), graph.node()
    keys = {key for stream in streams.values() for key in stream}
    infinity = 1 + sum(map(prices.cost, keys)) + prices.beta * sum(map(len, streams.values()))
    del keys
    if infinity >= 1 << 64:
        raise OverflowError("posting capacities exceed the portable u64 range")
    marks = {root: {} for root in streams}

    def mark(root, length):
        chain = marks[root]
        if length not in chain:
            chain[length] = graph.node()
        return chain[length]

    for (s, t), certificate in demands.items():
        for x, y in certificate.clauses():
            graph.arc(mark(("f", s), x), mark(("r", t), y), infinity)

    for role in "fr":
        def imply(a, b):
            # Prefix purchases are on the sink side for f and the source
            # side for r. Buying a requires buying b.
            if role == "f":
                graph.arc(b, a, infinity)
            else:
                graph.arc(a, b, infinity)

        owners = {}
        capacities = Counter()
        for root, chain in marks.items():
            if root[0] != role:
                continue
            stream = streams[root]
            previous = None
            start = 0
            for stop in sorted(chain):
                if stop > len(stream):
                    raise ValueError("missing prefix key")
                threshold = chain[stop]
                if prices.beta:
                    capacities[threshold] += prices.beta * (stop - start)
                if start:
                    imply(threshold, chain[start])
                for key in stream[start:stop]:
                    if key == previous:
                        continue  # Consecutive events may be in one aligned block.
                    previous = key
                    if key[0] != role:
                        raise ValueError("a key cannot cross orientations")
                    site = owners.get(key)
                    if site is None:
                        owners[key] = threshold
                    else:
                        # The first use can pay directly at its threshold.
                        # A second use promotes the key to a shared vertex.
                        if site > 0:
                            item = graph.node()
                            imply(site, item)
                            site = owners[key] = -item
                        imply(threshold, -site)
                start = stop

        for key, site in owners.items():
            capacities[abs(site)] += prices.cost(key)
        for v, cost in capacities.items():
            if role == "f":
                graph.arc(source, v, cost)
            else:
                graph.arc(v, sink, cost)
        del owners, capacities

    if solver:
        cost, reachable = solver(graph, source, sink)
    else:
        cost, reachable = graph.cut(source, sink)
    lengths = {}
    for root, chain in marks.items():
        lengths[root] = max((k for k, v in chain.items() if reachable[v] == (root[0] == "r")), default=0)
    if cost >= infinity or value(streams, lengths, prices) != cost:
        raise ArithmeticError("flow disagrees with reconstructed union")
    for (s, t), certificate in demands.items():
        if not certificate.decided(lengths["f", s], lengths["r", t]):
            raise ArithmeticError("reconstructed prefixes leave a demand undecided")
    return Purchase(lengths, cost)
