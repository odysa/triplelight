"""Semantic model of tree range queries. LCA and RMQ use explicit tiny tables."""
from collections import Counter
from itertools import product
from operator import itemgetter

from separable_model import ORDERS, instances, parse
from separable_windows import blockers, windows

ALL = (1 << 6)-1


class Node:
    def __init__(self, expr):
        if type(expr) is int:
            self.first = self.last = expr
            self.children = None
            return
        color, a, b = expr
        left, right = self.children = Node(a), Node(b)
        self.first, self.last = left.first, right.last
        self.sign = sum((1 << i) for i, order in enumerate(ORDERS)
                        if next(color[r] for r in order if color[r]) > 0)

    def size(self):
        return self.last + 1 - self.first

    def before(self, mask):
        return sum(n for pattern,n in self.profile.items() if pattern & mask == mask)


class Tree:
    def __init__(self, tree):
        self.root = Node(tree)
        self.first, self.end = self.root.first, self.root.last+1
        self.leaves, self.ancestor = {}, {}
        self.orders = [[] for _ in ORDERS]
        self.inverse = [{} for _ in ORDERS]
        self.index(self.root, Counter(), {})
        for k in range(len(ORDERS)):
            out = self.orders[k]
            self.visit(self.root, k, out)
            self.inverse[k] = {v:i for i,v in enumerate(out)}

    def index(self, node, profile, prior):
        node.profile, node.previous = profile, prior
        if node.children is None:
            self.leaves[node.first] = node
            self.ancestor[node.first,node.first] = node
            return
        a, b = node.children
        for u in range(a.first, a.last+1):
            for v in range(b.first,b.last+1):
                self.ancestor[u,v] = node
        left, right = profile.copy(), profile.copy()
        left[ALL^node.sign] += b.size()
        right[node.sign] += a.size()
        self.index(a, left, prior)
        advance = prior.copy()
        for k in range(len(ORDERS)):
            advance[k, bool(node.sign & (1 << k))] = a
        self.index(b, right, advance)

    def visit(self, node, k, out):
        if node.children is None:
            out.append(node.first)
        else:
            a,b = node.children
            if not node.sign & (1 << k):
                a,b = b,a
            self.visit(a, k, out)
            self.visit(b, k, out)

    def previous(self, k, z, lo, end):
        """Rightmost canonical leaf <= z with rank in [lo,end) under k."""
        if end <= lo or z < self.first:
            return -1
        z = min(z,self.end-1)
        v = self.inverse[k][z]
        if lo <= v < end:
            return z
        smaller = v >= end
        y = self.orders[k][end-1 if smaller else lo]
        parent = self.ancestor[min(z,y),max(z,y)]
        choice = parent.children[0] if y < z else parent.previous.get((k,smaller))
        if choice is None:
            return -1
        start = choice.before(1 << k)
        members = self.orders[k][max(lo,start):min(end,start+choice.size())]
        return max(members, default=-1)

    def dominance(self, cuts):
        """Count leaves in the prefix of each listed order, by prefix length."""
        if any(stop == 0 for stop in cuts.values()):
            return 0
        bounds = {k:self.orders[k][stop-1] for k, stop in cuts.items()}
        return self.count(self.root, bounds)

    def count(self, start, bounds):
        if not bounds:
            return start.size()
        mask = sum(1 << k for k in bounds)
        pivot = self.ancestor[min(bounds.values()),max(bounds.values())]
        answer = pivot.before(mask) - start.before(mask)
        if pivot.children is None:
            return answer+1
        a,b = pivot.children
        left = {k:v for k,v in bounds.items() if v <= a.last}
        right = {k:v for k,v in bounds.items() if v > a.last}
        if all(pivot.sign & (1 << k) for k in right):
            answer += self.count(a, left)
        if all(not pivot.sign & (1 << k) for k in left):
            answer += self.count(b, right)
        return answer


def join(rows, k, a, b):
    """Merge two tree views. Keep canonical ranks and number of earlier A leaves."""
    left, right, key = a.orders[k], b.orders[k], itemgetter(*ORDERS[k])
    positions = {}
    earlier = [0]
    i = j = 0
    while i < len(left) or j < len(right):
        if j == len(right) or i < len(left) and key(rows[left[i]]) < key(rows[right[j]]):
            v = left[i]
            i += 1
        else:
            v = right[j]
            j += 1
        positions[v] = len(positions)
        earlier.append(i)
    return positions, earlier


def frontier(rows, cap):
    """Adjacent greedy packets suffice to answer every suffix query."""
    n = len(rows)
    last = blockers(rows)
    result = [0] * n
    prev = None
    for (_, _, _, _, expr), _ in parse(rows, cap):
        tree = Tree(expr)
        if prev is not None:
            for k in range(6):
                ranks, earlier = join(rows, k, prev, tree)
                for j in range(tree.first, tree.end):
                    z = last[j]
                    result[j] = max(result[j],prev.first,j+1-cap)
                    if z < prev.first:
                        continue
                    span = [ranks[i] for i in range(z+1,j+1)]
                    lo, end = earlier[min(span)+1], earlier[max(span)]
                    x = prev.previous(k, z, lo, end)
                    result[j] = max(result[j],x+1)
        prev = tree
    for i in range(1,n):
        result[i] = max(result[i],result[i-1])
    return result


def check(tree, counts):
    n = tree.root.size()
    for k, values in enumerate(tree.orders):
        for lo in range(n):
            for end in range(lo+1,n+1):
                for z in range(tree.first,tree.end):
                    answer = tree.previous(k,z,lo,end)
                    expected = max((v for v in values[lo:end] if v<=z),default=-1)
                    assert answer == expected
                    counts["rectangles"] += 1
    for role_set in ((0,2,4), tuple(range(6))):
        choices = range(n+1) if len(role_set)==3 else sorted({0, max(1,n//2),n})
        for stop in product(choices,repeat=len(role_set)):
            cuts = dict(zip(role_set,stop))
            answer = tree.dominance(cuts)
            expected = sum(all(tree.inverse[k][v] < limit for k,limit in cuts.items())
                           for v in tree.orders[0])
            assert answer == expected
            counts[len(role_set)] += 1
    counts["trees"] += 1


def main():
    results, trees = Counter(), set()
    for name, rows in instances():
        for cap in ((4,16) if name=="ties" else (16,)):
            assert frontier(rows,cap) == list(windows(rows,cap))
            results["panels"] += 1
        for (_,_,_,_,expr), _ in parse(rows, 16):
            t = Tree(expr)
            signature = tuple(tuple(i-t.first for i in order) for order in t.orders)
            if signature not in trees:
                trees.add(signature)
                check(t, results)
    print(*(results[k] for k in ("panels","trees","rectangles",3,6)))


if __name__ == "__main__":
    main()
