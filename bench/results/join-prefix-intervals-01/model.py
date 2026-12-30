"""A feasible unit assignment and its reversible residual network.

Eligible sets are sorted disjoint half-open label ranges. Rows and labels are
zero-based. Input is a witness. Supplies are inherited and need not be stored.
"""
from bisect import bisect_left, insort_left
from itertools import accumulate


def components(adj):
    """Kosaraju, iterative to avoid a DFS recursion limit."""
    n = len(adj)
    rev = [[] for _ in range(n)]
    for x,row in enumerate(adj):
        for y in row:
            rev[y].append(x)
    seen = [False]*n
    order = []
    for a in range(n):
        if seen[a]:
            continue
        todo = [a]
        while todo:
            x = todo.pop()
            if x<0:
                order.append(~x)
            elif not seen[x]:
                seen[x] = True
                todo.append(~x)
                todo.extend(adj[x])
    comp = [-1]*n
    number = 0
    for a in reversed(order):
        if comp[a]>=0:
            continue
        todo = [a]
        while todo:
            x = todo.pop()
            if comp[x]<0:
                comp[x] = number
                todo.extend(rev[x])
        number += 1
    return comp


class Snapshot:
    def __init__(self,m,ranges,rows):
        assert m>=0
        self.m = m
        self.r = len(rows)
        self.rows = tuple(tuple(row) for row in rows)
        self.ranges = tuple(tuple(part) for part in ranges)
        self.offsets = tuple(accumulate(map(len,self.rows),initial=0))
        self.n = self.offsets[-1]
        self.word = tuple(y for row in self.rows for y in row)
        assert len(ranges)==self.r
        for row,allowed in zip(self.rows,self.ranges):
            assert all(x<y for x,y in zip(row,row[1:]))
            stop = 0
            for a,b in allowed:
                assert stop<=a<b<=m
                stop = b
        self.comp = components(self.residual(self.rows))[:m+self.r]

    def residual(self,rows):
        """All unoccupied labels lead upward through windows to eligible gaps."""
        adj = [[] for _ in range(self.m+self.r)]
        layers = [list(range(self.m))]
        h = 1
        while 2*h<=self.m:
            layer = []
            for j in range(self.m+1-2*h):
                out = len(adj)
                layer.append(out)
                adj.append([])
                adj[layers[-1][j]].append(out)
                adj[layers[-1][j+h]].append(out)
            layers.append(layer)
            h *= 2

        def incoming(a,b,t):
            if a<b:
                k = (b-a).bit_length()-1
                adj[layers[k][a]].append(t)
                if a+(1<<k)!=b:
                    adj[layers[k][b-(1<<k)]].append(t)

        for i,(row,allowed) in enumerate(zip(rows,self.ranges)):
            t = self.m+i
            j = 0
            for start,end in allowed:
                while j<len(row) and row[j]<end:
                    g = row[j]
                    assert start<=g
                    incoming(start,g,t)
                    adj[t].append(g)
                    start = g+1
                    j += 1
                incoming(start,end,t)
            assert j==len(row)
        return adj

    def internal(self,t):
        group = self.comp[self.m+t]
        return [x for a,b in self.ranges[t] for x in range(a,b) if self.comp[x]==group]

    def supports(self,t):
        return sorted(set(self.internal(t)).union(self.rows[t]))

    def extreme(self,t,largest):
        """Lock one more row member per residual search. Reuse other rows."""
        if len(self.rows[t])==0:
            return ()
        rows = [list(r) for r in self.rows]
        locked = [False]*self.m
        start = self.m+t
        for _ in range(len(rows[t])):
            adj = self.residual(rows)
            adj[start] = [g for g in rows[t] if not locked[g]]
            prev = [-1]*len(adj)
            prev[start] = start
            todo = [start]
            while todo:
                g = todo.pop()
                for h in adj[g]:
                    if prev[h]<0:
                        prev[h] = g
                        todo.append(h)
            candidates = (g for a,b in self.ranges[t] for g in range(a,b)
                          if not locked[g] and prev[g]>=0)
            x = (max if largest else min)(candidates)
            if x not in rows[t]:
                incoming = x
                j = x
                while True:
                    old = j
                    gap = prev[old]
                    assert self.m<=gap<self.m+self.r
                    j = prev[gap]
                    while j>=self.m+self.r:
                        j = prev[j]
                    assert j==start and t==gap-self.m or 0<=j<self.m
                    new = incoming if gap==start else j
                    row = rows[gap-self.m]
                    removed = row.pop(bisect_left(row,old))
                    assert removed==old
                    assert new not in row
                    insort_left(row,new)
                    if gap==start:
                        break
            locked[x] = True
        return tuple(rows[t])

    def extremes(self):
        lo = tuple(self.extreme(i,False) for i in range(self.r))
        hi = tuple(self.extreme(i,True) for i in range(self.r))
        return lo,hi


def solve_with_margins(m,ranges,degrees,counts):
    """Obtain the first witness by one augmenting-path feasibility solve.

    Tiny reference. Pending labels enter a BFS from every positive supply.
    A gap in deficit ends the path. The residual handles rerouting.
    """
    assert sum(degrees)==sum(counts) and min((*degrees,*counts),default=0)>=0
    assert len(ranges)==len(degrees) and len(counts)==m
    rows = [[] for _ in degrees]
    shape = Snapshot(m,ranges,rows)
    remaining = list(counts)
    for _ in range(sum(degrees)):
        adj = shape.residual(rows)
        todo = [g for g in range(m) if remaining[g]]
        prev = [-1]*len(adj)
        for g in todo:
            prev[g] = g
        found = None
        for g in todo:
            if m<=g<m+len(rows) and len(rows[g-m])<degrees[g-m]:
                found = g
                break
            for h in adj[g]:
                if prev[h]<0:
                    prev[h] = g
                    todo.append(h)
        if found is None:
            raise ValueError("infeasible margins")
        gap = found
        while True:
            x = prev[gap]
            while x>=m+len(rows):
                x = prev[x]
            assert 0<=x<m
            insort_left(rows[gap-m],x)
            if prev[x]==x:
                remaining[x] -= 1
                break
            gap = prev[x]
            rows[gap-m].remove(x)
    return Snapshot(m,ranges,rows)
