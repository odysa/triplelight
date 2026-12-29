"""Independent exact checks for composed draw promises and rooted cost bounds."""

from collections import Counter, defaultdict
from itertools import combinations, combinations_with_replacement, count, product
from math import comb, gcd
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT), str(ROOT / "bench/results/crj-price-game-01")]
from bench.vldb.crj.oracle.graph import Graph, offline
from capflow import Network


def need(condition, label):
    if not condition:
        raise AssertionError(label)


def graphs():
    report = Counter()
    for n in (4, 5):
        all_edges = list(combinations(range(n), 2))
        subsets = [[set(combinations(part, 2)) for part in combinations(range(n), j)]
                   for j in range(n+1)]
        for mask in range(1, 1 << len(all_edges)):
            edges = {edge for i, edge in enumerate(all_edges) if mask >> i & 1}
            maxima = [max(len(edges & cells) for cells in layer) for layer in subsets]
            for q in range(3, n):
                clique = any(cells <= edges for cells in subsets[q])
                b = 1 + max(len(edges), comb(q, 2))
                w, t = 2*(b*n+len(edges)), 2*(b*q+comb(q, 2))
                choices = {2*(b*i+j) for i, high in enumerate(maxima) for j in range(high+1)}
                need((t in choices) == clique, "original weights")
                a = 3*w-2*t
                augmented = {s+z for s in choices for z in (0, a, a+2*w)}
                end = max(augmented)
                need(0 in augmented and end == 6*w-2*t and gcd(*augmented) == 2, "fillers")
                need((end//2 in augmented) == clique, "half target")
                report["yes" if clique else "no"] += 1
    return report


def bound(small, target, plans):
    """Evaluate both sides at all knots of the piecewise linear cap bounds."""
    w = sum(small)
    weights = (*small, 4*w, 3*w)
    m, d, x, y = 16*w+1, 8*w, 4*w+target, 4*w-target
    r = 7*d + 5*len(weights)
    u, e = 3*(y*m+d)-r, 3*x*m-r
    need(e-u >= 2 and not (e-u) % 2 and u-(e-u)-8 >= 8, "scaled padding")
    knots = {1, 2, 8*w, 8*w+1}
    for a in weights:
        knots.update((a+1, 2*a+1))
    samples = 0
    for law in plans:
        mass = sum(n for n, _ in law)
        need(sum(n*sum(choice) for n, choice in law) == target*mass, "bad average")
        for k in knots:
            floor = u if k == 1 else e
            total = mass*floor
            for a in weights:
                f, rev = 4*a+2+3*min(k, 2*a+1), 7*a+5
                floor += min(f, rev)
            for n, choice in law:
                total += n*(r+sum(3*(min(k, 2*a+1)-a-1) for a in (*choice, 4*w)))
            slack = mass*(m+1)*floor - m*total
            if k in (1, 8*w+1):
                need(slack == 0 and floor == 3*m*(y if k == 1 else x), "untight endpoint")
            else:
                need(slack > 0, "nonpositive interior slack")
            samples += 1
    return samples


def equal_sum_test():
    """Use exact sumsets with all four independent large-block orientations."""
    result = Counter()
    for yes in (False, True):
        raw = (2, 4)
        w, t = sum(raw), 2
        originals = [s for s in ((), (2,), (4,), raw) if not (s == ((4,) if yes else (2,)))]
        for compose in (False, True):
            if compose:
                a, b = 3*w-2*t, 2*w
                small = (*raw, a, b)
                allowed = [s+add for s in originals for add in ((), (a,), (a, b))]
                goal = sum(small)//2
            else:
                small, allowed, goal = raw, originals, t
            total = sum(small)
            for d in range(1, 9):
                tail = 2*total
                z = total+tail
                target = (2*d+1)*z
                first = d*target-goal
                blocks = (*small, first, tail)
                enlarged = sum(blocks)
                midway = [(first, *s) for s in allowed]
                legal = [(), blocks, *midway]
                signed = {sum(s) + big*enlarged for s in legal for big in (0, 3, 4, 7)}
                target_all = 4*enlarged+target
                need(gcd(*signed) == 2 and not target_all % 2, "wrong period")
                reachable = 1
                limit = 2*d if compose else 2*d-1
                for j in range(1, limit+1):
                    previous, reachable = reachable, 0
                    for v in signed:
                        reachable |= previous << v
                    hit = bool((reachable >> (j*target_all)) & 1)
                    need(hit == ((j == d and yes) or j == 2*d), "unexpected draw count")
                    result["draw_counts"] += 1
                if compose and not yes and d >= 2:
                    # Even if caps other than U and E are ignored there is no
                    # two-plan witness at the minimum count of 2d draws.
                    possible = any(n*x+(2*d-n)*y == 2*d*target_all
                                   for x,y in combinations_with_replacement(signed, 2)
                                   for n in range(2*d+1))
                    need(not possible, "two plans at the no-instance minimum")
                    result["three_plan_checks"] += 1
                laws = [[(target, blocks), (enlarged-target, ())]]
                if yes:
                    choice = next(s for s in midway if sum(s) == d*target)
                    laws.append([(1, choice), (d-1, ())])
                if compose:
                    laws.append([(1, midway[0]), (1, midway[-1]), (2*d-2, ())])
                result["knots"] += bound(blocks, target, laws)
                result["laws"] += len(laws)
    return result


def failure_of_uncomposed_equality():
    # Five vertices, one edge and target clique size four.
    w, target = 72, 68
    allowed = {0, 14, 28, 30, 42, 44, 56, 58, 70, 72}
    need(all(x+y != 2*target for x,y in product(allowed, repeat=2)), "unexpected pair")
    for d in range(1, 5):
        t = (2*d+1)*3*w
        gate = d*t-target
        expanded = gate+3*w
        raw = {0, expanded} | {gate+x for x in allowed}
        choices = {x+h*expanded for x in raw for h in (0, 3, 4, 7)}
        sums = {0}
        for j in range(1, 2*d+1):
            sums = {x+y for x in sums for y in choices}
            need(j*(4*expanded+t) not in sums, "uncomposed gap closes unexpectedly")
    return dict(vertices=5, edges=1, clique_size=4, counts_excluded=20)


def build_tree(yes):
    """Orient disjoint star components and connect through an unseen center."""
    ids = count()
    center = next(ids)
    links, bridges, demands = [], [], []

    def component(side, length, shared=0):
        v = next(ids)
        arc = (lambda a,b: (a,b)) if side == "f" else (lambda a,b: (b,a))
        bridges.append(arc(center, v))
        for _ in range((length-1)//2):
            links.append(arc(v, next(ids)))
        owners = [next(ids) for _ in range(shared)]
        links.extend(arc(owner, v) for owner in owners)
        return owners or [v]

    small, t = (2, 4), 2
    w = sum(small)
    weights = (*small, 4*w, 3*w)
    left, right = [], []
    for a in weights:
        left.append(component("f", 3, 2*a+1))
        right.append([component("r", 5 if i <= a//2 else 3)[0] for i in range(2*a+1)])
        demands.extend(product(left[-1], right[-1]))
    i,j = (0, 1) if yes else (1, 0)
    demands.append((left[i][0], right[j][0]))
    d, x, y, m = 8*w, 4*w+t, 4*w-t, 16*w+1
    base = 7*d + 5*len(weights)
    u, e = 3*(y*m+d)-base, 3*x*m-base
    gap = e-u
    background = component("f", gap-1, 2) + component("f", 1, 2)
    remaining = u-gap-8
    fives = (2*remaining)%3
    threes = (remaining - 5*fives)//3
    for length in [3]*threes + [5]*fives:
        background.extend(component("f", length))
    guard = component("r", 2*((e+1)//2)+1)[0]
    demands.extend((s, guard) for s in background)
    vertices = list(range(next(ids)))
    undirected = defaultdict(set)
    for a,b in links+bridges:
        undirected[a].add(b)
        undirected[b].add(a)
    radius_two = {center} | undirected[center] | set().union(*(undirected[v] for v in undirected[center]))
    need(len(links)+len(bridges)+1 == len(vertices) == len(radius_two), "not a radius-two tree")
    need(len(set(demands)) == len(demands), "duplicate demands")
    before = Graph(vertices, links)
    after = Graph(vertices, links+bridges)
    for plus in (True, False):
        old = offline(before, demands, plus, False)
        current = offline(after, demands, plus, False)
        need(old == current and not any(current.decisions.values()), "changed verdict")
        need(current.one_sided == current.meeting, "meeting shortcut")
    streams = {}
    for role, roots, adj, original in zip("fr", zip(*demands), after.orient(False),
                                          before.orient(False), strict=True):
        for root in set(roots):
            need(adj[root], "empty starting list")
            queue = [root]
            cells = []
            for v in queue:
                need(v != center and adj.get(v) == original.get(v), "visible connector")
                previous = None
                for dest in (*adj.get(v, ()), None):
                    cells.append((role, v, previous))
                    if dest is not None:
                        queue.append(dest)
                        previous = dest
            need(len(cells) == len(set(cells)), "repeated position")
            streams[role, root] = cells
    network = Network(streams, current.one_sided)
    roots = max(Counter(k[0] for k in streams).values())
    saturation = max(Counter(c for cells in streams.values() for c in cells).values())
    need(saturation == 8*w+1 < roots, "wrong saturation")
    opt = {}
    for k in range(1, saturation+1):
        opt[k] = network.optimize(((k, 1),), None)[2]["lower"]
    need((opt[1], opt[saturation]) == (3*y*m, 3*x*m), "axis floors")
    mixed = network.optimize(((1, 1), (roots, 1)), None)[2]["lower"]
    need(mixed == 3*d*(m+1), "weighted price")

    plans = []
    for flags in product((False, True), repeat=len(weights)):
        if flags[j] and not flags[i]:
            continue
        chosen = set(background)
        for q, f in enumerate(flags):
            chosen.update(left[q] if f else right[q])
        need(all(s in chosen or t in chosen for s,t in demands), "uncovered")
        hits = Counter(c for (_, v), row in streams.items() if v in chosen for c in row)
        hist = Counter(hits.values())
        values = {k:sum(n*min(mul, k) for mul,n in hist.items()) for k in opt}
        need(values[1]+values[saturation] == mixed, "incorrect face")
        plans.append((flags, chosen, values))
    winners = [flags for flags, _, costs in plans if all(m*costs[k] <= (m+1)*opt[k] for k in opt)]
    need(len(winners) == int(yes), "wrong pure winner")

    maxdraws = 3*(10**60+1)
    low = next(p for p in plans if p[0] == (False, False, True, False))
    high = next(p for p in plans if p[0] == (True, True, True, False))
    h, counts = {}, defaultdict(list)
    for key, row in streams.items():
        role, v = key
        q = maxdraws//3 * (2*(v in low[1]) + (v in high[1]))
        h[key] = q if role == "r" else maxdraws-q
        for c in row:
            counts[c].append(q)
    need(all(h["f",s] <= h["r",v] for s,v in demands), "invalid heights")
    multiplicity = Counter(tuple(sorted(q, reverse=True)) for q in counts.values())
    for k, floor in opt.items():
        cost = sum(n*sum(q[:k]) for q,n in multiplicity.items())
        need(cost == maxdraws//3*(2*low[2][k]+high[2][k]), "compressed witness mismatch")
        margin = (m+1)*maxdraws*floor - m*cost
        need(margin >= 0 and (margin == 0) == (k in (1, saturation)), "wrong tight caps")
    return dict(vertices=len(vertices), demands=len(demands), vertices_per_role_bound=roots,
                checked_caps=saturation, pure_winners=len(winners), count_bits=maxdraws.bit_length())


if __name__ == "__main__":
    print(json.dumps(dict(graphs=graphs(), sums=equal_sum_test(),
                          uncomposed=failure_of_uncomposed_equality(),
                          trees=[build_tree(x) for x in (False, True)]), sort_keys=True, indent=2))
