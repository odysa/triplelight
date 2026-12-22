"""Exercise the bounded-fanout extension and small-cluster accounting."""
from collections import Counter
from itertools import product
from random import Random


class Branch:
    def __init__(self, n, base, axes, rng, shape):
        self.start = base
        self.size = n
        self.end = base + n
        self.children = []
        self.perms = []
        self.keys = []
        if n == 1:
            self.views = [[base] for _ in range(axes)]
            self.nodes = 1
            return
        degree = rng.randint(2, min(6, n))
        cuts = [0]
        if shape == "chain":
            cuts += list(range(1, degree))
        else:
            cuts += sorted(rng.sample(range(1,n), degree-1))
        cuts.append(n)
        for left, end in zip(cuts, cuts[1:]):
            self.children.append(Branch(end-left,base+left,axes,rng,shape))
        self.nodes = 1+sum(x.nodes for x in self.children)
        self.views = []
        for k in range(axes):
            order = list(range(degree))
            if k:
                rng.shuffle(order)
            self.perms.append(order)
            self.keys.append([order.index(i) for i in range(degree)])
            self.views.append([v for i in order for v in self.children[i].views[k]])

    def includes(self, z):
        return self.start <= z < self.end

    def child(self, z):
        return next(i for i,chunk in enumerate(self.children) if chunk.includes(z))

    def lca(self, a, b):
        node = self
        while a != b or node.children:
            i = node.child(a)
            if node.children[i].includes(b):
                node = node.children[i]
            else:
                break
        return node

    def directions(self, i, j):
        return sum(1 << k for k,rank in enumerate(self.keys) if rank[i]<rank[j])

    def prepare(self, outside, hints):
        self.sides = outside
        self.hints = hints
        for j, child in enumerate(self.children):
            tally, nearest = outside.copy(), hints.copy()
            for i, other in enumerate(self.children):
                if i == j:
                    continue
                signature = self.directions(i, j)
                tally[signature] += other.size
                if i < j:
                    for k in range(len(self.perms)):
                        nearest[k,bool(signature & (1 << k))] = self
            child.prepare(tally, nearest)

    def before(self, mask):
        return sum(n for color,n in self.sides.items() if color & mask == mask)

    def count(self, refs):
        if not refs:
            return self.size
        pivot = self.lca(min(refs.values()), max(refs.values()))
        mask = sum(1 << k for k in refs)
        answer = pivot.before(mask) - self.before(mask)
        if not pivot.children:
            return answer+1
        loc = {k:pivot.child(v) for k,v in refs.items()}
        for i, chunk in enumerate(pivot.children):
            if any(pivot.keys[k][i] > pivot.keys[k][j] for k,j in loc.items()):
                continue
            answer += chunk.count({k:v for k,v in refs.items() if loc[k] == i})
        return answer

    def previous(self, z, k, lo, end):
        view = self.views[k]
        at = view.index(z)
        if lo <= at < end:
            return z
        earlier = at >= end
        node = self.lca(z,view[end-1 if earlier else lo])
        for here in (node,node.hints.get((k,earlier))):
            if here is None:
                continue
            choices = []
            for child in here.children[:here.child(z)]:
                start = child.before(1<<k)
                a, b = max(start,lo), min(start+child.size,end)
                if a < b:
                    choices.append(max(view[a:b]))
            if choices:
                return max(choices)
        return -1


def groups(node, b):
    """Each group has one connected interior and at most degree-many holes."""
    def heavy(tree):
        return [c for c in tree.children if c.nodes >= b]

    length = 0
    while len(kids := heavy(node)) == 1:
        child = kids[0]
        length += node.nodes-child.nodes
        node = child
        if length >= b:
            yield length,1
            length = 0
    if length:
        yield length,1
    yield node.nodes - sum(c.nodes for c in kids), len(kids)
    for child in kids:
        yield from groups(child, b)


def trial(rng, n, count, shape, tally):
    tree = Branch(n,0,count,rng,shape)
    tree.prepare(Counter(), {})
    for k, view in enumerate(tree.views):
        for i in range(n):
            for hi in range(i+1,n+1):
                for z in range(n):
                    result = tree.previous(z,k,i,hi)
                    assert result == max((v for v in view[i:hi] if v <= z),default=-1)
                    tally["previous"] += 1
    for _ in range(150):
        refs = {}
        want = set(range(n))
        for k, order in enumerate(tree.views):
            if rng.randint(0,4):
                cap = rng.randrange(n)
                refs[k] = order[cap]
                want.intersection_update(order[:cap+1])
        assert tree.count(refs) == len(want)
        tally["prefix"] += 1
    for b in (2,3,5,7):
        parts = list(groups(tree,b))
        assert sum(x for x,_ in parts) == tree.nodes
        assert all(x<=7*b and d<=6 for x,d in parts)
        assert len(parts) <= 5*(tree.nodes//b)+1
        tally["clusters"] += 1
    tally["trees"] += 1


def main():
    rng = Random(0x571279af)
    tally = Counter()
    for shape, d, n in product(("chain","mixed"), (2,3,6), range(1,14)):
        for _ in range(4):
            trial(rng, n, d, shape, tally)
    print(*(tally[k] for k in ("trees","previous","prefix","clusters")))


if __name__ == "__main__":
    main()
