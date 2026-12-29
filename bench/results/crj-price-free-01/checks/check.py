"""Independent tree and whole-root checks for two genuinely unpaid caps."""

from collections import Counter
from fractions import Fraction as Q
from itertools import combinations_with_replacement, product
import json


def require(condition, context):
    if not condition:
        raise ValueError(context)


def add(*vectors):
    return tuple(map(sum, zip(*vectors, strict=True)))


def curve(hist):
    return tuple(sum(n * min(k, j) for j, n in enumerate(hist, 1)) for k in range(1, 5))


class Tree:
    def __init__(self):
        self.out, self.inc = [], []

    def new(self):
        self.out.append([])
        self.inc.append([])
        return len(self.out) - 1

    def link(self, a, b, reverse):
        if reverse:
            a, b = b, a
        require(a != b and b not in self.out[a] and a not in self.out[b], (a, b))
        self.out[a].append(b)
        self.inc[b].append(a)

    def side(self, hist, reverse):
        private, pair, trio, quad = hist
        require(private >= 8 and min(pair, trio, quad) > 0, hist)
        require([x % 2 for x in hist] == [0, 0, 0, 1], hist)

        def prefix(cells, dest):
            for _ in range(cells // 2):
                node = self.new()
                self.link(node, dest, reverse)
                dest = node
            return dest

        four = prefix(quad - 1, self.new())
        three = prefix(trio, four)
        two = prefix(pair, three)
        return [prefix(private - 6, two), prefix(2, two), prefix(2, three), prefix(2, four)]

    def connector(self, starts, reverse):
        if len(starts) == 1:
            return starts[0]
        a = self.new()
        self.link(a, starts[0], reverse)
        self.link(a, self.connector(starts[1:], reverse), reverse)
        return a

    def verify(self):
        edges = sum(map(len, self.out))
        degree = max(len(a) + len(b) for a, b in zip(self.out, self.inc))
        queue, seen = [0], {0}
        for x in queue:
            for y in self.out[x] + self.inc[x]:
                if y not in seen:
                    seen.add(y)
                    queue.append(y)
        require(len(seen) == len(self.out) == edges + 1 and degree == 3, "tree")
        return len(seen), edges, degree

    def events(self, root, reverse):
        adjacency = self.inc if reverse else self.out
        queue, seen = [root], {root}
        cells = []
        for x in queue:
            previous = None
            for y in sorted(adjacency[x]):
                cells.append((reverse, x, previous))
                previous = y
                if y not in seen:
                    seen.add(y)
                    queue.append(y)
            cells.append((reverse, x, previous))
        require(len(cells) == len(set(cells)) > 1, "root stream")
        return cells


def enumerate_block(tree, roots, histograms, visited):
    sides = []
    for reverse, (starts, hist) in enumerate(zip(roots, histograms, strict=True)):
        streams = [tree.events(root, reverse) for root in starts]
        touched = {x for stream in streams for _, x, _ in stream}
        require(visited.isdisjoint(touched), "search regions overlap")
        visited.update(touched)
        owners = Counter()
        for i, stream in enumerate(streams):
            for cell in stream:
                owners[cell] |= 1 << i
        require(Counter(mask.bit_count() for mask in owners.values()) ==
                Counter(dict(enumerate(hist, 1))), hist)
        sides.append(Counter(owners.values()))
    # Every pair in a 4 x 4 block must exhaust at least one endpoint.
    valid = []
    for f, r in product(range(16), repeat=2):
        if not all(f & (1 << i) or r & (1 << j) for i, j in product(range(4), repeat=2)):
            continue
        costs = tuple(sum(cells * min(k, (active & group).bit_count())
                          for active, owners in zip((f, r), sides)
                          for group, cells in owners.items())
                      for k in range(1, 5))
        valid.append(((f, r), costs))
    require(len(valid) == 31, "block purchases")
    return valid, sides


def largest_counts(owner_lists, heights, draws):
    costs = [Q(0) for _ in range(4)]
    for sides, h in zip(owner_lists, heights, strict=True):
        for reverse, owners in enumerate(sides):
            for mask, count in owners.items():
                purchases = [h if reverse else draws - h for i in range(4) if mask & (1 << i)]
                purchases.sort(reverse=True)
                for k in range(1, 5):
                    costs[k-1] += count * sum(purchases[:k])
    return tuple(x / draws for x in costs)


def audit(blocks, draws, heights, expected_floors, expected_ratio, price=(1, 1)):
    g = Tree()
    roots = [[g.side(hist, reverse) for reverse, hist in enumerate(block)] for block in blocks]
    z, w = [g.connector([block[side][0] for block in roots], side) for side in range(2)]
    g.link(z, w, False)
    n, edges, degree = g.verify()
    visited = set()
    plans, owners = zip(*(enumerate_block(g, r, h, visited) for r, h in zip(roots, blocks)))
    require(len(visited) == n - 2*(len(blocks)-1), "unexpected connector traversal")
    prices = []
    for plan in product(*plans):
        masks, costs = zip(*plan)
        c = add(*costs)
        prices.append((price[0]*c[0] + price[1]*c[3], masks, c))
    minimum = min(p[0] for p in prices)
    floors = tuple(min(c[i] for _, _, c in prices) for i in range(4))
    ratio = Q(minimum, price[0]*floors[0]+price[1]*floors[3])
    require((floors, ratio) == (expected_floors, expected_ratio), (floors, ratio))
    corners = {}
    for value, masks, c in prices:
        if value != minimum:
            continue
        require(all(m in ((0, 15), (15, 0)) for m in masks), "extra purchases tied")
        key = tuple(int(m == (0, 15)) for m in masks)
        corners[key] = c
    require(len(corners) == 4, "price face")
    changes = []
    for i in range(len(blocks)):
        steps = set()
        for state, c in corners.items():
            alt = state[:i] + (1,) + state[i+1:]
            if not state[i] and alt in corners:
                steps.add(tuple(a-b for a, b in zip(corners[alt], c)))
        require(len(steps) <= 1, "nonmodular switch")
        if steps:
            changes.append(steps.pop())
    require(sum(bool(x[0] or x[3]) for x in changes) == 1, "paid rank")
    require(all(Q(h).denominator == 1 for h in heights[:-1]), "paid step fractional")
    require(Q(heights[-1]).denominator > 1, "neutral witness integral")
    mean = largest_counts(owners, heights, draws)
    target = tuple(ratio*b for b in floors)
    for i, x in enumerate(mean):
        require(x == target[i] if i in (0, 3) else x < target[i], (mean, target))
        require(draws*x <= (draws*target[i])//1, "floor-tightened test")
    counts = []
    for j in range(1, 2*draws + 1):
        paid, full, only2, only3 = 0, 0, 0, 0
        for law in combinations_with_replacement(corners.values(), j):
            sums = add(*law)
            if any(sums[k] != j*target[k] for k in (0, 3)):
                continue
            paid += 1
            ok2, ok3 = [sums[k] <= j*target[k] for k in (1, 2)]
            full += ok2 and ok3
            only2 += ok2
            only3 += ok3
        counts.append(dict(draws=j, paid=paid, paid_plus_cap2=only2, paid_plus_cap3=only3, all=full))
    at_d = counts[draws-1]
    require(at_d["paid_plus_cap2"] > 0 and at_d["paid_plus_cap3"] > 0, "single cap failure")
    require([r["draws"] for r in counts if r["all"]] == [2*draws], counts)
    return dict(vertices=n, arcs=edges, max_degree=degree, demands=16*len(blocks),
                feasible_whole=len(prices), floors=floors, factor=str(ratio),
                forward_reverse_curves=[[curve(f), curve(r)] for f, r in blocks],
                corners={"".join(map(str, k)): v for k, v in sorted(corners.items())},
                free_changes=changes, witness_heights=list(map(str, heights)),
                continuous_mean=list(map(str, mean)), schedule_multisets=counts)


def main():
    interior = [
        ((8, 4, 4, 3), (12, 2, 6, 1)),
        ((10, 2, 8, 1), (8, 8, 2, 3)),
    ]
    endpoint = [
        ((12, 4, 2, 5), (16, 2, 6, 1)),
        ((8, 6, 2, 5), (16, 2, 6, 1)),
        ((12, 2, 14, 1), (8, 14, 2, 5)),
    ]
    result = dict(interior=audit(interior, 3, (1, Q(3, 2)), (40, 62, 76, 80), Q(61, 60)),
                  endpoint=audit(endpoint, 1, (1, 0, Q(1, 2)), (73, 114, 139, 146), Q(75, 73)))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
