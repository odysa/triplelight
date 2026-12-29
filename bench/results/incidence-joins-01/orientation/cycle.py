"""Independent weighted four-part ring model. Vertices are (part, local ID)."""

from collections import defaultdict
from incidence import require


class Ring:
    def __init__(self, arcs):
        self.arcs = arcs
        self.adj = defaultdict(lambda: ({}, {}))
        for (u, v), w in arcs.items():
            require(u[0] in range(4) and v[0] == (u[0]+1) % 4 and w > 0,
                    "positive edge in cyclic part order")
            self.adj[u][1][v] = w
            self.adj[v][0][u] = w
        self.rank = {v: (len(a)+len(b), v) for v, (a, b) in self.adj.items()}

    def ordered(self):
        return {(u,v) for u,v in self.arcs if self.rank[u] > self.rank[v]}

    def local(self, ties="even"):
        """Membership in the result means forward arrow, never a change to the RDF atom."""
        cw = set()
        for u, v in self.arcs:
            a, b = len(self.adj[u][0]), len(self.adj[v][1])
            if b < a or (b == a and (ties == "clockwise" or u[0] % 2 == 0)):
                cw.add((u,v))
        return cw

    def mass(self):
        return sum(min(len(self.adj[u][0]), len(self.adj[v][1])) for u, v in self.arcs)

    def direct(self):
        """Raw four-way multiplication, used only on tiny supports."""
        total = 0
        for (a,b), ab in self.arcs.items():
            if a[0] == 0:
                for c, bc in self.adj[b][1].items():
                    for d, cd in self.adj[c][1].items():
                        total += ab*bc*cd*self.adj[d][1].get(a, 0)
        return total

    def priority(self):
        answer = scans = accepted = 0
        for u, sides in self.adj.items():
            temp = defaultdict(int)
            for sign, neighbors in enumerate(sides):
                for v, uv in neighbors.items():
                    if self.rank[v] >= self.rank[u]:
                        continue
                    for z, vz in self.adj[v][sign].items():
                        scans += 1
                        if self.rank[z] >= self.rank[u]:
                            continue
                        accepted += 1
                        if sign == 0:
                            temp[z] += uv*vz
                        else:
                            answer += uv*vz*temp.get(z, 0)
        return answer, scans, accepted

    def forecast(self, cw):
        outs = {v: [0, 0] for v in self.adj}
        for e in self.arcs:
            if e in cw:
                outs[e[0]][1] += 1
            else:
                outs[e[1]][0] += 1
        phi = linear = turns = 0
        for u, (left, right) in self.adj.items():
            a, b = len(left), len(right)
            x, y = outs[u]
            phi += a*b-x*y
            linear += (a-x)*b + (b-y)*a
            turns += (a-x)*y + x*(b-y)
        require(2*phi == linear+turns, "wedge ledger")
        return phi, linear, turns

    def count(self, cw, primary=0, roots=(0, 1)):
        """One root per diagonal. B, D, I correspond to columns 0, 1, 2."""
        require(primary in (0, 1), "owner diagonal")
        require(roots in ((0,1), (2,1), (0,3), (2,3)), "one root per diagonal")
        incoming = {v: ([], []) for v in self.adj}
        outgoing = {v: ([], []) for v in self.adj}
        for (u,v), w in self.arcs.items():
            if (u,v) in cw:
                outgoing[u][1].append((v,w))
                incoming[v][0].append((u,w))
            else:
                incoming[u][1].append((v,w))
                outgoing[v][0].append((u,w))

        def branch(root, side):
            for v, uv in outgoing[root][side]:
                for z, vz in incoming[v][side]:
                    yield z, 0, uv*vz
                for z, vz in outgoing[v][side]:
                    yield z, 1, uv*vz
            for v, uv in incoming[root][side]:
                for z, vz in incoming[v][side]:
                    yield z, 2, uv*vz

        answer = visits = 0
        for u in self.adj:
            if u[0] not in roots:
                continue
            sums = defaultdict(lambda: [0, 0, 0])
            for z, kind, value in branch(u, 1):
                sums[z][kind] += value
                visits += 1
            for z, kind, value in branch(u, 0):
                b, d, i = sums.get(z, (0, 0, 0))
                if primary == u[0] % 2 or kind == 0:
                    answer += value*(b+d+i)
                else:
                    answer += value*(b+(d if kind == 1 else i))
                visits += 1
        return answer, visits

    def polish(self, start):
        """A fixed pair of sweeps. Accept only an exact decrease in structural wedges."""
        cw = set(start)
        outs = {u: [0,0] for u in self.adj}
        for u,v in self.arcs:
            if (u,v) in cw:
                outs[u][1] += 1
            else:
                outs[v][0] += 1
        for order in (self.arcs, reversed(self.arcs)):
            for u, v in order:
                if (u,v) in cw and outs[u][0] < outs[v][1]:
                    cw.remove((u,v))
                    outs[u][1] -= 1
                    outs[v][0] += 1
                elif (u,v) not in cw and outs[v][1] < outs[u][0]:
                    cw.add((u,v))
                    outs[u][1] += 1
                    outs[v][0] -= 1
        return cw
