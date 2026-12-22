"""Check weighted crossing queries independently of the choice of sibling sets."""
from bisect import bisect_left
from collections import Counter
from itertools import product
from random import Random


class Block:
    def __init__(self, n, rng, shape):
        self.count = n
        self.kids = []
        self.mass = rng.randint(0, 8)
        if n > 1:
            k = 1 if shape == "path" else min(n-1, rng.randint(1, 5))
            cuts = [0, *sorted(rng.sample(range(1, n-1), k-1)), n-1]
            for a, b in zip(cuts, cuts[1:]):
                c = Block(b-a, rng, shape)
                self.kids.append(c)
                self.mass += c.mass
        self.heavy = None

    def stamp(self, rng, cost, all_nodes):
        self.cost = cost
        self.lo = len(all_nodes)
        all_nodes.append(self)
        for child in self.kids:
            upper = self.mass - child.mass
            child.stamp(rng, cost+rng.choice([0, upper, rng.randint(0, upper)]), all_nodes)
        self.hi = len(all_nodes)

    def walk(self):
        yield self
        for child in self.kids:
            yield from child.walk()

    def contains(self, point):
        return self.lo <= point.lo < self.hi


def lowbit(bits):
    return (bits & -bits).bit_length()-1


class Short:
    def __init__(self, head, up):
        self.up = up
        self.nodes = sorted(head.walk(), key=lambda x: (x.cost, x.lo))
        self.keys = [x.cost for x in self.nodes]
        for i, u in enumerate(self.nodes):
            u.bottom = self
            u.mask = sum(1 << j for j, v in enumerate(self.nodes) if v.contains(u))
            assert u.mask >> i == 1

    def first(self, u, k):
        start = bisect_left(self.keys, k)
        bit = lowbit(u.mask & -(1 << start))
        assert bit >= 0
        return self.nodes[bit]


class Path:
    def __init__(self, head, chunk):
        self.base = head.cost
        self.chunk = chunk
        self.nodes = []
        u = head
        while u is not None:
            self.nodes.append(u)
            u.path = self
            u = u.heavy
        # The explicit delimiter positions here stand for unary select.
        self.cuts = [0]
        self.mask = []
        self.leads = []
        for i, node in enumerate(self.nodes):
            q, r = divmod(node.cost-self.base, chunk)
            while q >= len(self.mask):
                self.mask.append(0)
                self.cuts.append(i)
                self.leads.append([])
            if not self.mask[q] >> r & 1:
                self.mask[q] |= 1 << r
                self.leads[q].append(i)
            self.cuts[-1] += 1

    def first(self, k):
        if k > self.nodes[-1].cost:
            return None
        q, r = divmod(k-self.base, self.chunk)
        active = self.mask[q] & -(1 << r)
        if active:
            pos = (self.mask[q] & ((1 << r)-1)).bit_count()
            return self.nodes[self.leads[q][pos]]
        return self.nodes[self.cuts[q+1]]


class Skeleton:
    def __init__(self, root, word):
        self.word = word
        self.paths = {}
        self.fusions = 0
        if root.count <= word:
            Short(root, None)
        else:
            self.partition(root)
            self.cover(root, [])
        self.space = sum(len(path.mask) + len(path.nodes) for path in self.paths.values())
        steps = root.count.bit_length()
        assert self.space <= 2*root.count + root.mass*steps//word
        assert self.fusions <= root.count*steps//word

    def partition(self, node):
        node.bottom = None
        node.top = 1
        for child in node.kids:
            if child.count <= self.word:
                Short(child, node)
            else:
                self.partition(child)
                node.top += child.top
                if node.heavy is None or child.top > node.heavy.top:
                    node.heavy = child

    def cover(self, head, prefix):
        path = self.paths[head] = Path(head, self.word)
        word = [*prefix, head]
        path.heads = word
        path.keys = [v.cost for v in word]
        self.fusions += len(word)
        for node in path.nodes:
            for child in node.kids:
                if child != node.heavy and child.bottom is None:
                    self.cover(child, word)

    def first(self, u, k, tally):
        if u.bottom is not None:
            up = u.bottom.up
            if up is None or up.cost < k:
                tally["short"] += 1
                return u.bottom.first(u, k)
            u = up
        route = u.path
        p = bisect_left(route.keys, k)-1
        assert p >= 0
        possible = self.paths[route.heads[p]].first(k)
        if possible and possible.contains(u):
            tally["heavy"] += 1
            return possible
        tally["light"] += 1
        return route.heads[p+1]


def holes(rng, tally):
    # Simulate exit paths with zero, one and several large sibling holes.
    for h in range(7):
        for _ in range(100):
            n = rng.randrange(1, 32)
            ordinary = [rng.randrange(4) for _ in range(n)]
            exits = [rng.randrange(n+1) for _ in range(h)]
            masses = [rng.randrange(1, 400) for _ in range(h)]
            local = [sum(ordinary[:i+1]) for i in range(n)]
            masks = [sum(1 << k for k, e in enumerate(exits) if e <= i) for i in range(n)]
            true = [v+sum(t for e,t in zip(exits, masses) if e <= i) for i,v in enumerate(local)]
            for q in {q for v in true for q in (v, v+1) if 0 < q <= true[-1]}:
                found = n
                for bits in set(masks):
                    target = q-sum(m for k,m in enumerate(masses) if bits >> k & 1)
                    bounded = min(local[-1]+1,max(0,target))
                    rank = next((i for i in range(n) if masks[i] == bits and local[i] >= bounded), n)
                    found = min(found, rank)
                assert found == bisect_left(true, q)
                tally["cluster"] += 1


def main():
    tally = Counter()
    rng = Random(0x18AFB02)
    for n, shape, b in product((1, 3, 7, 23, 71, 149), ("mixed", "path"), (1, 3, 7, 11)):
        for _ in range(8):
            root = Block(n, rng, shape)
            nodes = []
            root.stamp(rng, 0, nodes)
            table = Skeleton(root, b)
            for node in nodes:
                path = [v for v in nodes if v.contains(node)]
                values = [u.cost for u in path]
                for k in {x for t in values for x in (t, t+1) if 0 < x <= node.cost}:
                    assert table.first(node, k, tally) == path[bisect_left(values, k)]
            tally["skeletons"] += 1
    holes(rng, tally)
    print(*(tally[k] for k in ("skeletons", "short", "heavy", "light", "cluster")))


if __name__ == "__main__":
    main()
