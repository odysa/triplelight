"""Proofs from negative verdicts and already observed edges. No relation reader."""
from collections import Counter, defaultdict

from ..oracle.cut import _Flow


class Observed:
    def __init__(self):
        self.edges = set()
        self.cursors = {}
        self.negative = []
        self.events = 0

    def zero(self, *_):
        pass  # Free decisions never require an exhausted prefix.

    def event(self, _round, _s, _t, role, cursor, value):
        self.events += 1
        self.cursors[role, cursor.root] = cursor
        if value is not None:
            v = cursor.pending[0]
            self.edges.add((v, value) if role == "f" else (value, v))

    def decide(self, _round, s, t, proof):
        if not proof[1]:
            self.negative.append((s, t))

    def finish(self):
        self.vertices = {v for pair in self.negative for v in pair}
        outgoing, incoming = defaultdict(list), defaultdict(list)
        for s, t in sorted(self.edges):
            outgoing[s].append(t)
            incoming[t].append(s)
            self.vertices.update((s, t))
        self.adj = {"f": outgoing, "r": incoming}

    def degree(self, role, v):
        return len(self.adj[role].get(v, ())) + 1  # Include the end marker.

    def arrived(self, role, v):
        cursor = self.cursors.get((role, v))
        return cursor.arrived if cursor else ()

    def packing(self):
        """One unsaturated vertex at a time, starting at the root."""
        heads, sources, budget = {}, {}, {}

        def next_vertex(role, root):
            yield root
            for v in sorted(self.arrived(role, root)):
                if v != root:
                    yield v

        def front(role, root):
            key = role, root
            if key not in sources:
                sources[key] = next_vertex(role, root)
            active = heads.get(key)
            while active is None or not budget[role, active]:
                active = next(sources[key], None)
                if active is None:
                    heads[key] = None
                    return None
                budget.setdefault((role, active), self.degree(role, active))
            heads[key] = active
            return active

        for i, (s, t) in enumerate(self.negative):
            while (u := front("f", s)) is not None and (v := front("r", t)) is not None:
                amount = min(budget["f", u], budget["r", v])
                yield i, u, v, amount
                budget["f", u] -= amount
                budget["r", v] -= amount

    def verify(self, witness):
        """Check a sparse dual independently of how its entries were chosen."""
        spent = Counter()
        lower = support = 0
        for i, u, v, amount in witness:
            if (any(type(x) is not int or x < 0 for x in (i, u, v, amount))
                    or i >= len(self.negative) or not amount):
                raise ValueError("invalid packing record")
            s, t = self.negative[i]
            for side, root, vertex in (("f", s, u), ("r", t, v)):
                if root != vertex and vertex not in self.arrived(side, root):
                    raise ValueError("missing reachability evidence")
                spent[side, vertex] += amount
                if spent[side, vertex] > self.degree(side, vertex):
                    raise ValueError("packing exceeds vertex capacity")
            lower += amount
            support += 1
        return dict(lower=lower, support=support)

    def private(self, extend):
        """Bound mandatory deliveries with at most another E known-edge visits."""
        lengths = {}
        remaining = self.events if extend else 0
        incomplete = 0
        for s, t in self.negative:
            for side, v in (("f", s), ("r", t)):
                if (side, v) in lengths:
                    continue
                cursor = self.cursors.get((side, v))
                reached = set(self.arrived(side, v))
                reached.add(v)
                work = sum(self.degree(side, w) for w in reached)
                if cursor and (cursor.length > work or (cursor.done and cursor.length != work)):
                    raise ValueError("inconsistent partial graph or cursor")
                pending = list(cursor.pending) if cursor else [v]
                while pending:
                    row = self.adj[side].get(pending.pop(), ())
                    if len(row) > remaining:
                        incomplete += 1
                        break
                    remaining -= len(row)
                    for w in row:
                        if w not in reached:
                            reached.add(w)
                            pending.append(w)
                            work += self.degree(side, w)
                lengths[side, v] = work
        return lengths, (self.events if extend else 0) - remaining, incomplete

    def cut(self, lengths, alpha, beta, solver=None):
        """Minimum mandatory closure on H for the supplied private obligations."""
        if (any(type(x) is not int or x < 0 for x in (alpha, beta))
                or not (alpha or beta)):
            raise ValueError("nonnegative prices with at least one positive component required")
        graph = _Flow()
        s, t = graph.node(), graph.node()
        infinity = 1 + 2*alpha*(len(self.edges) + len(self.vertices)) + beta*sum(lengths.values())
        if infinity >= 1 << 64:
            raise OverflowError("closure capacity exceeds u64")
        choices = {}
        for role in "fr":
            def charge(amount):
                v = graph.node()
                if role == "f":
                    graph.arc(s, v, amount)
                else:
                    graph.arc(v, t, amount)
                return v

            if alpha:
                vertices = {v: charge(alpha*self.degree(role, v)) for v in self.vertices}
                # Forward purchases are sink-side. Reverse purchases are
                # source-side and require predecessors of the physical edge.
                for u, v in self.edges:
                    if u != v:
                        graph.arc(vertices[v], vertices[u], infinity)
            if beta:
                roots = {}
                for (side, v), work in lengths.items():
                    if side != role:
                        continue
                    root = roots[v] = charge(beta*work)
                    if alpha:
                        if role == "f":
                            graph.arc(vertices[v], root, infinity)
                        else:
                            graph.arc(root, vertices[v], infinity)
                choices[role] = roots
            else:
                choices[role] = vertices

        for v, w in self.negative:
            graph.arc(choices["f"][v], choices["r"][w], infinity)
        total, side = solver(graph, s, t) if solver else graph.cut(s, t)
        if total >= infinity:
            raise ArithmeticError("infeasible negative cut")
        if any(side[choices["f"][v]] and not side[choices["r"][w]] for v, w in self.negative):
            raise ArithmeticError("incomplete negative cover")
        return dict(lower=total, nodes=len(graph.edges), arcs=len(graph.to)//2)
