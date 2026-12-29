"""Exact matching law, laminar resource transfer and checks on small posting graphs."""

import itertools
import json
from collections import Counter, defaultdict, deque
from fractions import Fraction as Q
from math import ceil


def cost(resources, selected, k):
    return sum(c * min(k, len(owners & selected)) for owners, c in resources.items())


def matching(r):
    """The matching resource family of EXACT.md. Roots have labels 0 through 2r-1."""
    q = 1 + Q(1, 8*r*r)
    tau = Q(1, 8*r)
    mu = [tau/(r-1)] * (r-1) + [1-tau]
    a = [q**(-i) for i in range(r+1)] + [Q(0)]
    g = [0, 0] + [sum(mu[r-i:]) - a[i]*sum(mu[i-1:]) for i in range(2, r+1)]
    resources = Counter()
    for i in range(1, r+1):
        resources[frozenset([i-1])] += Q(32) + g[i]
        resources[frozenset([r+i-1])] += Q(100*r if i == 1 else 32)
        resources[frozenset(range(i))] += a[i] - a[i+1]
    resources[frozenset(range(r, 2*r))] += 1
    assert all(c > 0 for c in resources.values())
    return resources, q, mu, a, g


def check_law(r):
    resources, q, mu, a, g = matching(r)
    caps = range(1, r+1)
    rows = {
        j: [32*r + sum(g[1:j+1]) + sum(a[1:min(j, k)+1]) + min(k, r-j) for k in caps]
        for j in caps
    }
    for flags in range(1 << r):
        selected = {i if flags >> i & 1 else r+i for i in range(r)}
        actual = [cost(resources, selected, k) for k in caps]
        j = flags.bit_count() if flags & 1 else r
        assert all(v >= u for u, v in zip(rows[j], actual))
        if flags == (1 << j) - 1:
            assert actual == rows[j]

    def dot(row):
        return sum(w * x for w, x in zip(mu, row))

    J = dot(rows[r])
    floor = [min(col) for col in zip(*rows.values())]
    assert all(dot(row) == J for row in rows.values())
    assert floor[:-1] == rows[r][:-1]
    U = rows[r][-1] - floor[-1]
    assert 7 * (1-mu[-1])/8 <= U <= Q(1, 8)
    for j in range(1, r):
        E = [sum(a[max(j,k)+1:r+1]) - max(0, r-j-k) for k in caps]
        assert all(x >= Q(7, 8) for x in E[:-1]) and E[-1] == 0
        assert all(u - v == x - dot(E) for u, v, x in zip(rows[j], rows[r], E))

    v = J / dot(floor)
    delta = v - 1
    cumulative = [Q(0)]
    cumulative.extend(delta*(1+q**k)/(q**(r+1)-1) for k in range(2, r))
    cumulative.extend([1 - v*(1-U/a[r]), Q(1)])
    probs = [y-x for x, y in itertools.pairwise(cumulative)]
    assert len(probs) == r and min(probs) > 0 and sum(probs) == 1
    for k, b in enumerate(floor):
        assert sum(p * rows[j][k] for j, p in enumerate(probs, 1)) == v*b
    result = dict(width=r, choices=1 << r, positive_probabilities=len(probs))
    if r == 2:
        result["example"] = dict(rows=[[str(x) for x in col] for col in rows.values()],
                                 price=list(map(str, mu)), law=list(map(str, probs)),
                                 ratio=str(v), floor=list(map(str, floor)))
    return result


class Graph:
    def __init__(self):
        self.n = 0
        self.adj = [defaultdict(list), defaultdict(list)]
        self.payload = {}
        self.middle = [None, None]

    def vertex(self):
        self.n += 1
        return self.n

    def arc(self, role, u, v):
        assert u != v and v not in self.adj[role][u]
        self.adj[role][u].append(v)
        self.adj[1-role][v].append(u)

    def chain(self, role, head, length):
        for _ in range(length):
            v = self.vertex()
            self.arc(role, head, v)
            head = v
        return head

    def ports(self, role, head, labels):
        head = self.chain(role, head, 1)
        if len(labels) == 1:
            return {labels[0]: head}
        mid = len(labels)//2
        return self.ports(role, head, labels[:mid]) | self.ports(role, head, labels[mid:])

    def merge(self, role, ends):
        if len(ends) == 1:
            return ends[0]
        head = self.vertex()
        mid = len(ends)//2
        for children in (ends[:mid], ends[mid:]):
            self.arc(role, self.merge(role, children), head)
        return head

    def side(self, role, access, resources, scale):
        """Make the inclusion tree, then insert a private branch at each owner set."""
        sets = {frozenset(access)} | {frozenset([i]) for i in access}
        sets.update(owners for owners in resources if owners <= access.keys())
        ordered = sorted(sets, key=lambda s: (len(s), sorted(s)))
        children = defaultdict(list)
        for owners in ordered[:-1]:
            parent = next(other for other in ordered if owners < other)
            assert all(owners.isdisjoint(sibling) for sibling in children[parent])
            children[parent].append(owners)
        top = {}
        for owners in ordered:
            if len(owners) == 1:
                head = access[next(iter(owners))]
            else:
                head = self.merge(role, [top[child] for child in children[owners]])
            if owners in resources:
                head = self.chain(role, head, 1)
                size = ceil(scale*resources[owners] + Q(1, 2))
                vertices = []
                for i in range(size):
                    parent = vertices[(i-1)//2] if i else head
                    leaf = self.chain(role, parent, 1)
                    vertices.append(leaf)
                    self.payload[leaf] = role, owners
            top[owners] = head
        return top[ordered[-1]]

    def check_shape(self, r, starts, expected, tree):
        fwd, rev = self.adj
        reached = {starts[0]}
        queue = deque(reached)
        while queue:
            u = queue.popleft()
            assert len(fwd[u]) + len(rev[u]) <= 3
            for v in fwd[u] + rev[u]:
                if v not in reached:
                    queue.append(v)
                    reached.add(v)
        assert len(reached) == self.n
        degree = {u: len(rev[u]) for u in reached}
        ready = [u for u in reached if not degree[u]]
        order = []
        while ready:
            u = ready.pop()
            order.append(u)
            for v in fwd[u]:
                degree[v] -= 1
                if not degree[v]:
                    ready.append(v)
        assert len(order) == self.n
        if tree:
            assert sum(map(len, fwd.values())) == self.n-1
        for s in range(r):
            paths = Counter({starts[s]: 1})
            for u in order:
                for v in fwd[u]:
                    paths[v] += paths[u]
            for t in range(r, 2*r):
                assert paths[starts[t]] == expected[s, t]

    def bfs(self, role, root, descending):
        """Record discovery times and an event per neighbor or list end."""
        seen = {root: 0}
        queue = deque([root])
        events = []
        crossing = None
        while queue:
            u = queue.popleft()
            items = sorted(self.adj[role][u], reverse=descending)
            for previous, v in zip([0] + items, items + [0]):
                events.append((role, u, previous))
                if (u, v) == self.middle[role]:
                    crossing = len(events)
                if v and v not in seen:
                    seen[v] = len(events)
                    queue.append(v)
        assert len(events) == len(set(events))
        return seen, crossing, events


def construct(r, variant, scale, delay=True):
    resources = matching(r)[0]
    total = sum(resources.values())
    resources = {owners: c/total for owners, c in resources.items()}
    graph = Graph()
    starts = {i: graph.vertex() for i in range(2*r)}
    original = {(s, s+r) for s in range(r)}
    pairs = set(itertools.product(range(r), range(r, 2*r)))
    shortcuts = pairs - original if variant == "positive_product" else set()
    if shortcuts:
        links = []
        for role in (0, 1):
            ports = {}
            for i, root in starts.items():
                incidences = sorted(pair for pair in shortcuts if pair[role] == i)
                if incidences:
                    ports.update(graph.ports(role, root, incidences))
            links.append(ports)
        for pair in sorted(shortcuts):
            graph.arc(0, links[0][pair], links[1][pair])
    heads = []
    stem = 5 + 2*r.bit_length() if shortcuts else 1
    for role in (0, 1):
        access = {i: graph.chain(role, starts[i], stem)
                  for i in range(role*r, role*r+r)}
        head = graph.side(role, access, resources, scale)
        if variant != "negative_tree" and delay:
            head = graph.chain(role, head, stem + 4*r + (scale+1).bit_length() + 2)
        heads.append(head)
    if variant == "negative_tree":
        i, j = r-1, r
        assert (i, j) not in original
        old_f, old_b = starts[i], starts[j]
        starts[i], starts[j] = graph.vertex(), graph.vertex()
        for u, v in itertools.pairwise((starts[i], old_b, old_f, starts[j])):
            graph.arc(0, u, v)
        expected = {pair: int(pair == (i, j)) for pair in pairs}
    else:
        graph.arc(0, *heads)
        graph.middle = [tuple(heads), tuple(reversed(heads))]
        expected = {pair: 1 + int(pair in shortcuts) for pair in pairs}
    graph.check_shape(r, starts, expected, not shortcuts)
    return graph, starts, original, shortcuts, resources


def check_graph(r, variant, scale):
    graph, starts, original, shortcuts, resources = construct(r, variant, scale)
    covers = [mask for mask in range(1 << (2*r))
              if all(mask & ((1 << s) | (1 << t)) for s, t in original)]
    assert len(covers) == 3**r
    count = Counter(graph.payload.values())
    assert {owners for _, owners in count} == set(resources)
    for (_, owners), size in count.items():
        assert resources[owners] <= Q(2*size-1, 2*scale) < resources[owners] + Q(1, scale)
    stats = Counter()
    for descending in (False, True):
        traces = {i: graph.bfs(i//r, vertex, descending) for i, vertex in starts.items()}
        for s, t in original:
            f, x, _ = traces[s]
            b, y, _ = traces[t]
            meeting = f.keys() & b.keys()
            if variant == "negative_tree":
                assert not meeting
                stats["disjoint_searches"] += 1
            else:
                assert f[starts[t]] >= x and b[starts[s]] >= y
                for node in meeting:
                    assert f[node] >= x or b[node] >= y
                stats["possible_meetings"] += len(meeting)
        addresses, short = Counter(), Counter()
        for root, (seen, cross, events) in traces.items():
            stop = max((seen[starts[t]] for s, t in shortcuts if s == root), default=0)
            if stop:
                assert stop < cross
                stats["shortcut_prefixes"] += 1
            for i, key in enumerate(events, 1):
                addresses[key] |= 1 << root
                if i <= stop:
                    short[key] |= 1 << root
                if key[1] in graph.payload:
                    assert i > stop and (cross is None or i < cross)
                    side, owners = graph.payload[key[1]]
                    assert side == root//r and root in owners
            for node, (_, owners) in graph.payload.items():
                assert (node in seen) == (root in owners)
        for u in range(1, graph.n+1):
            for v in graph.adj[0][u]:
                assert (0, u, v) in addresses or (1, v, u) in addresses
        for key, mask in addresses.items():
            if key[1] in graph.payload:
                assert mask == sum(1 << i for i in graph.payload[key[1]][1])
        classes = Counter((mask, short[key], key[1] in graph.payload)
                          for key, mask in addresses.items())
        routing_count = sum(n for (_, _, resource), n in classes.items() if not resource)
        for choice in covers:
            selected = {i for i in range(2*r) if choice >> i & 1}
            for k in range(1, r+1):
                ideal = cost(resources, selected, k)
                forced = full = 0
                for (owners, shortcuts_seen, resource), n in classes.items():
                    value = n * min(k, ((owners & choice) | shortcuts_seen).bit_count())
                    full += value
                    if resource:
                        forced += value
                assert 2*scale*ideal <= forced <= full
                assert full <= 2*scale*ideal + k*(2*len(resources) + routing_count)
                stats["completion_caps"] += 1
    return stats, graph.n


def missing_delay():
    graph, starts, _, _, _ = construct(3, "positive_tree", 257, delay=False)
    late = 0
    for descending in (False, True):
        for root, start in starts.items():
            _, cross, events = graph.bfs(root//3, start, descending)
            late += sum(u in graph.payload for _, u, _ in events[cross:])
    assert late > 0
    return late


def nondominated(pairs):
    best = None
    for left, right in sorted(set(pairs)):
        if best is None or right < best:
            yield left, right
            best = right


def two_cap_law(rows):
    """The optimum is pure or at the intersection of two normalized cost lines."""
    b1, b2 = rows[0][0], rows[-1][1]
    pure = [(max(Q(x, b1), Q(y, b2)), (i,), Q(1)) for i, (x, y) in enumerate(rows)]
    best = min(pure)
    for i, j in itertools.combinations(range(len(rows)), 2):
        x, y = rows[i]
        u, v = rows[j]
        d, e = b2*x - b1*y, b2*u - b1*v
        if d < 0 < e:
            p = Q(e, e-d)
            value = (p*x + (1-p)*u)/b1
            assert value == (p*y + (1-p)*v)/b2
            best = min(best, (value, (i, j), p))
    value, indices, p = best
    return dict(rows=rows, deterministic=str(min(pure)[0]), value=str(value),
                support_indices=indices, first_weight=str(p))


def two_root_examples():
    """All minimal prefix corners, then all combinations across the two matching pairs."""
    results = {}
    for scale in (11, 101, 1001):
        results[scale] = {}
        for variant in ("positive_tree", "negative_tree"):
            graph, starts, pairs, _, _ = construct(2, variant, scale)
            for descending in (False, True):
                traces = {i: graph.bfs(i//2, root, descending) for i, root in starts.items()}
                addresses = sorted({key for _, _, events in traces.values() for key in events})
                index = {key: i for i, key in enumerate(addresses)}
                for meeting in (False, True):
                    options = []
                    for s, t in sorted(pairs):
                        x, _, fwd = traces[s]
                        y, _, rev = traces[t]
                        if variant == "negative_tree":
                            corners = [(len(fwd), 0), (0, len(rev))]
                        else:
                            corners = [(x[starts[t]], 0), (0, y[starts[s]])]
                            if meeting:
                                corners.extend((x[u], y[u]) for u in x.keys() & y.keys())
                        group = []
                        for i, j in nondominated(corners):
                            events = fwd[:i] + rev[:j]
                            mask = sum(1 << index[key] for key in events)
                            assert mask.bit_count() == i+j
                            group.append((mask, i+j))
                        options.append(group)
                    rows = [((a | b).bit_count(), i+j)
                            for (a, i), (b, j) in itertools.product(*options)]
                    result = two_cap_law(list(nondominated(rows)))
                    result["corners"] = len(rows)
                    result["nodes"] = graph.n
                    if scale == 1001:
                        assert Q(result["value"]) < Q(result["deterministic"])
                    elif not meeting:
                        assert result["value"] == result["deterministic"] == "1"
                    key = "false" if variant == "negative_tree" else "direct"
                    if variant == "positive_tree" and meeting:
                        key = "meet_descending" if descending else "meet_ascending"
                    assert results[scale].setdefault(key, result) == result
    return results


def main():
    results = {"exact": [check_law(r) for r in range(2, 10)], "physical": two_root_examples()}
    cases = Counter()
    sizes = []
    for variant, r, scale in itertools.product(
        ("positive_tree", "negative_tree", "positive_product"), (2, 3, 4), (11, 101, 1001)
    ):
        stats, nodes = check_graph(r, variant, scale)
        cases.update(stats)
        cases[variant] += 1
        sizes.append(nodes)
    results.update(graphs=cases, largest_graph=max(sizes),
                   resource_events_after_undelayed_crossing=missing_delay())
    print(json.dumps(results, indent=2, sort_keys=True))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    main()
