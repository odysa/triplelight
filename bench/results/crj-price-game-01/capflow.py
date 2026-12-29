"""An exact weighted sum of capped charges on oriented posting cells."""

from collections import Counter, defaultdict

from bench.vldb.crj.oracle.cut import _Flow
from bench.vldb.crj.prefixes.flow import verify
from game import check, evaluate


def histogram(streams, lengths):
    uses = Counter()
    for root, n in lengths.items():
        prefix = streams[root][:n]
        check(len(prefix) == n and len(set(prefix)) == n, "invalid or repeated position")
        uses.update(prefix)
    return tuple(sorted(Counter(uses.values()).items()))


def variable_precision(graph, source, sink):
    """Recover and independently check each edge flow, including wide capacities."""
    optimum, reachable = graph.cut(source, sink)
    sent = graph.capacity[1::2]
    for i, amount in enumerate(sent):
        graph.capacity[2 * i] += amount
        graph.capacity[2 * i + 1] = 0
    value, seen = verify(graph, source, sink, sent)
    check(value == optimum and seen == reachable, "inconsistent Python flow")
    return value, seen


class Network:
    """Compile the clauses once while the inspected prefixes are unchanged."""

    def __init__(self, streams, demands):
        self.streams = streams
        self.demands = demands
        self.marks = {root: {} for root in streams}
        self.next_node = 2
        self.implications = []
        self.groups = []
        self.events = 0

        def position(root, n):
            chain = self.marks[root]
            if n not in chain:
                chain[n] = self.next_node
                self.next_node += 1
            return chain[n]

        for (s, t), cert in demands.items():
            for x, y in cert.clauses():
                self.implications.append((position(("f", s), x), position(("r", t), y)))
        for role in "fr":
            owners = defaultdict(list)
            for root, chain in self.marks.items():
                if root[0] != role:
                    continue
                start = 0
                stream = streams[root]
                for stop, v in sorted(chain.items()):
                    check(start < stop <= len(stream), "invalid milestone")
                    if start:
                        u = chain[start]
                        self.implications.append((u, v) if role == "f" else (v, u))
                    for key in stream[start:stop]:
                        check(key[0] == role, "cross-orientation charge")
                        owners[key].append(v)
                    start = stop
                self.events += start
            # Many consecutive cells have identical lists of owners. One
            # scaled gadget suffices for each distinct list.
            self.groups.append(Counter(tuple(chain) for chain in owners.values()))

    def optimize(self, weights, backend):
        bound = 1 + self.events * sum(w for _, w in weights)
        net = _Flow()
        for _ in range(self.next_node):
            net.node()
        for u, v in self.implications:
            net.arc(u, v, bound)
        for is_reverse, groups in enumerate(self.groups):

            def pay(u, v, w):
                net.arc(v, u, w) if is_reverse else net.arc(u, v, w)

            terminal = is_reverse
            linear = Counter()
            for chain, count in groups.items():
                unit = 0
                for k, price in weights:
                    if len(chain) <= k:
                        unit += price * count
                        continue
                    # For forward positions a purchase places a threshold on
                    # the sink side. The auxiliary node pays either per marked
                    # position or once at the cap. Reverse all arcs for reverse.
                    aux = net.node()
                    pay(terminal, aux, k * price * count)
                    for node in chain:
                        pay(aux, node, price * count)
                if unit:
                    for node in chain:
                        linear[node] += unit
            for node, amount in linear.items():
                pay(terminal, node, amount)
        engine = backend if bound < 1 << 64 and backend else variable_precision
        value, seen = engine(net, 0, 1)
        lengths = {
            root: max((n for n, v in chain.items() if seen[v] == (root[0] == "r")), default=0)
            for root, chain in self.marks.items()
        }
        check(0 <= value < bound, "infeasible cut")
        curve = histogram(self.streams, lengths)
        check(value == evaluate(curve, weights), "wrong histogram price")
        for (s, t), cert in self.demands.items():
            check(cert.decided(lengths["f", s], lengths["r", t]), "uncovered demand")
        return (
            lengths,
            curve,
            dict(lower=value, vertices=len(net.edges), arcs=len(net.to) // 2, wide=bound >= 1 << 64),
        )
