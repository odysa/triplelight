"""Which join weights can be recovered from partially ordered postings?

Vertices 0..m-1 denote the sorted labels. Vertex m+i is a gap of one
subject. Every sorted row selects distinct labels from [lo,hi). The input
is one feasible assignment. The invariant depends only on row sizes,
intervals and column sums. No other placement information is promised.
"""

class Classes:
    """Canonical names for equality requirements on the labels."""

    def __init__(self, m):
        self.parent = list(range(m))
        self.sizes = [1] * m

    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def equate(self, a, b):
        a = self.find(a)
        b = self.find(b)
        if a == b:
            return
        if self.sizes[a] > self.sizes[b]:
            a, b = b, a
        self.parent[a] = b
        self.sizes[b] += self.sizes[a]

    def names(self):
        first = {}
        return tuple(first.setdefault(self.find(i), i) for i in range(len(self.parent)))


def residual(m, allowed, rows):
    if not 1 <= m <= 384 or len(allowed) != len(rows) or len(rows) > 384:
        raise ValueError("invalid or unsupported size")
    adj = [[] for _ in range(m+len(rows))]
    for h, (domain, row) in enumerate(zip(allowed, rows, strict=True),m):
        choices = set(domain)
        if len(choices)!=len(domain) or any(x<0 or x>=m for x in choices):
            raise ValueError("invalid labels")
        used = set(row)
        if tuple(sorted(used))!=tuple(row) or not used.issubset(choices):
            raise ValueError("the witness must be a sorted strict subset listing")
        for g in domain:
            if g in used:
                adj[h].append(g)
            else:
                adj[g].append(h)
    return adj

def mobile_graph(adj):
    """Undirected edges that may occur on a directed cycle."""
    n = len(adj)
    back = [[] for _ in adj]
    seen = set()
    order = []
    for x, row in enumerate(adj):
        for y in row:
            back[y].append(x)

    def visit(x):
        seen.add(x)
        for y in adj[x]:
            if y not in seen:
                visit(y)
        order.append(x)

    for x in range(n):
        if x not in seen:
            visit(x)

    scc = [-1]*n
    for x in reversed(order):
        if scc[x] != -1:
            continue
        scc[x] = x
        todo = [x]
        while todo:
            for y in back[todo.pop()]:
                if scc[y] == -1:
                    scc[y] = x
                    todo.append(y)
    return [[y for y in row + back[x] if scc[y] == scc[x]]
            for x,row in enumerate(adj)]


def blocks(adj):
    """Edge blocks delimited by articulation vertices."""
    seen = {}
    low = {}
    stack = []
    result = []

    def dfs(x, parent):
        seen[x] = low[x] = len(seen)
        for y in adj[x]:
            if y not in seen:
                cut = len(stack)
                stack.append((x,y))
                dfs(y,x)
                low[x] = min(low[x],low[y])
                if low[y] >= seen[x]:
                    result.append(stack[cut:])
                    del stack[cut:]
            elif y != parent and seen[y] < seen[x]:
                stack.append((x,y))
                low[x] = min(low[x],seen[y])

    for x in range(len(adj)):
        if x not in seen:
            dfs(x,-1)
    if stack:
        raise AssertionError("unassigned edges")
    return result

def certificate(m, domains, rows, *, intervals=True):
    """Partition of labels enforcing exactly the invariant weight vectors."""
    if intervals:
        if not all(0 <= a <= b <= m for a,b in domains):
            raise ValueError("invalid domain bounds")
        domains = [range(a,b) for a,b in domains]
    adj = residual(m, domains, rows)
    groups = Classes(m)
    occupied = [[] for _ in rows]
    for edges in blocks(mobile_graph(adj)):
        if len(edges) < 4:
            raise AssertionError("an internal residual edge must lie on a cycle")
        spokes = {}
        root = min(edges[0])
        for x,y in edges:
            g,t = sorted((x,y))
            groups.equate(root,g)
            spokes.setdefault(t-m,[]).append(g)
        for h, labels in spokes.items():
            lo,hi = min(labels),max(labels)
            occupied[h].append((lo,hi))
    for spans, row in zip(occupied,rows,strict=True):
        spans.sort()
        end = -1
        pos = 0
        for lo, hi in spans:
            if lo <= end:
                if intervals:
                    raise AssertionError("overlapping blocks in an interval domain")
                # Allowed sets with holes can let two distinct exchanges
                # cross, even when either exchange alone would be invisible.
                groups.equate(end,lo)
            end = max(end,hi)
            # A membership can be forced while its sorted rank changes.
            while pos < len(row) and row[pos] < lo:
                pos += 1
            while pos < len(row) and row[pos] <= end:
                groups.equate(lo,row[pos])
                pos += 1
    return groups.names()


def invariant(classes, weights):
    if len(classes) != len(weights):
        raise ValueError("signature length")
    return all(weights[i]==weights[group] for i,group in enumerate(classes))
