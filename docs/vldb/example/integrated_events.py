"""Independently reconstruct graph IDs, event tapes and every final path proof."""

from collections import Counter, defaultdict
from itertools import product

from bench.vldb.crj.oracle import cut, graph
from ..role_costs import require


def profile(start, adjacency):
    queue = [start]
    reached = {start}
    sequence = []
    for root in queue:
        for x in adjacency.get(root, ()):
            sequence.append(x)
            if x not in reached:
                reached.add(x)
                queue.append(x)
        sequence.append(None)
    return sequence


class Demand:
    def __init__(self, triples, shape, witnesses):
        # All fixture terms are IRIs. Their external dictionary ranks
        # are lexicographic, with high tag one.
        names = sorted({term for row in triples for term in row})
        ids = {term: (1 << 60) + j for j, term in enumerate(names)}
        edges = [(ids[x], ids[y]) for x, p, y in triples if p == "edge"]
        self.graph = graph.Graph(set(ids.values()), sorted(edges))
        self.positive = {(ids[row[0]], ids[row[1]]) for row in witnesses}

        def subjects(p):
            return {x for x, pred, y in triples if pred == p and y == p.upper()}

        left = subjects("a")
        if shape != "unary":
            left &= subjects("b") & subjects("c")

        def factor(keys, arm):
            if shape != "weighted":
                return {ids[x]: 1 for x in keys}
            return dict(Counter(ids[x] for x, p, _ in triples if p == arm and x in keys))

        self.source, self.target = factor(left, "left"), factor(subjects("d"), "right")
        self.cells = sorted(self.positive if shape == "coupled" else product(self.source, self.target))
        oracle = graph.offline(self.graph, self.cells, True, False)
        self.certificates = oracle.meeting
        require(oracle.decisions == {cell: cell in self.positive for cell in self.cells},
                "graph closure disagrees with requested pairs")
        self.lower = cut.minimum(self.certificates).cost

    def factors(self, trace, count):
        require(trace["count"] == count, "wrong weighted result")
        for tag, expected in (("source", self.source), ("target", self.target)):
            ids = trace[tag + "_ids"]
            require(ids == sorted(expected) and trace[tag + "_weights"] == [expected[x] for x in ids],
                    f"incorrect {tag} ID weights")
        require(sum(self.source[s]*self.target[t] for s, t in self.positive) == count,
                "folded count differs")

    def events(self, path, trace):
        require(path["strategy"] == trace["strategy"] == "meeting" and not path["fallback"]
                and trace["plus"] and not trace["inverse"] and trace["predicate_known"]
                and not trace["zero"] and not path["trace_omitted"], "different path")
        require(path["events"] == len(trace["events"]) and
                path["edges"] == sum(row[6] is not None for row in trace["events"]),
                "events missing")
        require(path["events"] <= 2*self.lower, "observed cost above twice optimum")
        require(path["pairs"] == len(trace["pairs"]) == len(trace["decisions"]),
                "wrong explicit count")
        directions = self.graph.orient(False)
        tape = {(tag, root): profile(root, adj)
                for tag, adj, side in (("f", directions[0], self.source),
                                       ("r", directions[1], self.target))
                for root in side}
        depths = defaultdict(int)
        observed = defaultdict(list)
        rounds = defaultdict(list)
        for step, s, t, tag, root, position, vertex, end in trace["events"]:
            require((s, t) in self.certificates and root == (s if tag == "f" else t),
                    "unrequested pair")
            role = tag, root
            depths[role] += 1
            require(position == depths[role] <= len(tape[role]) and vertex == tape[role][position-1]
                    and end is (position == len(tape[role])), "different neighbor, order or end")
            rounds[step].append(tag)
            observed[role].append(step)
        # The unary variant can open one additional source with a single
        # forward event. This fixture uses no later reservation redemptions.
        solo = [i for i, tags in rounds.items() if tags == ["f"]]
        require(set(rounds) == set(range(1, path["rounds"] + 1))
                and all(sorted(tags) in (["f", "r"], ["f"]) for tags in rounds.values())
                and not path.get("contact_redeemed")
                and len(solo) == path.get("contact_reserved", 0)
                and (not solo or solo == [len(self.target) + 1]), "different opening")
        require([row[1:3] for row in trace["decisions"]] == trace["pairs"], "changed order")
        for step, s, t, why, yes in trace["decisions"]:
            pair = s, t
            i = sum(r <= step for r in observed["f", s])
            j = sum(r <= step for r in observed["r", t])
            left = set(tape["f", s][:i]) - {None}
            right = set(tape["r", t][:j]) - {None}
            proof = dict(meet=bool(left & right), reverse=s in right, forward=t in left,
                         exhaust=(i == len(tape["f", s]) or j == len(tape["r", t])))
            require(proof[why] and self.certificates[pair].decided(i, j)
                    and yes is (pair in self.positive), "unsupported explicit decision")
        for (s, t), cert in self.certificates.items():
            require(cert.decided(depths["f", s], depths["r", t]), "unsettled final pivot")
        return self.lower
