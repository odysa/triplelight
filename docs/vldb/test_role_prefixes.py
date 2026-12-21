"""Check prefix transport against raw term BFS and independent fixed-point answers."""

from collections import Counter
from itertools import islice, product
import unittest

from bench.vldb.crj.oracle import cut, graph
from .role_prefixes import Projection, costs, paired


def require(ok, reason):
    if not ok:
        raise ArithmeticError(reason)


def _closure(g, inverse):
    rows = g.orient(inverse)[0]
    paths = {(s, t) for s in rows for t in rows[s]}
    for w in g.nodes:
        paths |= {(s, t) for s in g.nodes for t in g.nodes
                  if (s, w) in paths and (w, t) in paths}
    return paths


def _raw(g, pairs, plus, inverse, seats):
    model = graph.offline(g, pairs, plus, inverse)
    if seats is None or seats == 0:
        return model.meeting if seats is None else model.one_sided
    rows, cols = g.orient(inverse)
    excluded = {v for pair in pairs for v in pair}

    def labels(x, edges):
        arrivals = graph.complete(x, edges, 100_000).arrivals
        return dict(islice(((v, i) for v, i in arrivals.items() if v not in excluded), seats))

    result = {}
    for (s, t), cert in model.one_sided.items():
        if cert == cut.FREE:
            result[s, t] = cert
            continue
        f, r = labels(s, rows), labels(t, cols)
        meetings = [(f[v], r[v]) for v in f.keys() & r.keys()]
        result[s, t] = cut.Certificate.witnesses(cert.points[-1][0], cert.points[0][1], meetings)
    return result


def _embedding(root, adjacency, owner, other, tape, excluded, seats):
    """Find the earliest eventwise embedding and audit every transition."""
    raw = graph.Cursor(root, adjacency)
    image = [0]
    labels = {}
    positions = []
    while not raw.done:
        v = raw.pending[0]
        x = raw.step()
        positions.append((v, x))
        depth = image[-1]
        if depth < len(tape.steps) and tape.steps[depth] == (owner[v], x):
            depth += 1
        image.append(depth)
        if x is None:
            continue
        require(tape.hits[other[x]] <= depth, "positive arrival lost")
        if seats and x not in excluded and len(labels) < seats:
            labels.setdefault(x, depth)
    if seats is not None:
        require(list(labels.items()) == list(tape.labels.items()), "wrong labels, order or projected depth")
    require(image[-1] == len(tape.steps), "projected tape is not a subsequence")
    return image, positions


def _transport(raw, model, adjacency, pairs, seats, stats):
    optimum = cut.minimum(raw)
    cost, paid = costs(model.certs)
    excluded = {v for pair in pairs for v in pair}

    def axis(which, roots, owner, other, tapes):
        image = {}
        projected = Counter()
        postings, collapsed = set(), set()
        for root, depth in roots.items():
            role = owner[root]
            if role not in tapes:
                require(depth == 0, "paid for a free root")
                continue
            tape = tapes[role]
            scale, raw_keys = _embedding(root, adjacency[which], owner, other, tape, excluded, seats)
            image[root] = scale
            projected[role] = max(projected[role], scale[depth])
            postings.update(raw_keys[:depth])
            collapsed.update(tape.steps[:scale[depth]])
            stats["prefixes"] += len(scale)
        require(len(collapsed) <= len(postings), "extra unique postings")
        return image, projected, len(postings), len(collapsed)

    xs, left, f, fp = axis(0, optimum.forward, model.source, model.target, model.forward)
    ys, right, r, rp = axis(1, optimum.reverse, model.target, model.source, model.reverse)
    for (s, t), cert in raw.items():
        if cert == cut.FREE:
            continue
        after = model.certs[model.key(s, t)]
        for i, j in cert.points:
            require(after.decided(xs[s][i], ys[t][j]), "a certificate failed to transfer")
            stats["corners"] += 1
    translated = cut.Allocation(left, right)
    translated.check(model.certs)
    require(cost <= translated.cost <= optimum.cost, "offline work grew")
    stats["batches"] += 1
    stats["strict"] += cost < optimum.cost
    stats["posting_strict"] += fp + rp < f + r
    stats["online_worse"] += paid > paired(raw)


def _case(g, pairs, stats, *, plus=True, inverse=False, seats=None, attributes=(), weights=None,
          literal=False):
    model = Projection(g, pairs, plus=plus, inverse=inverse, seats=seats,
                       other_predicates=attributes, literal=literal)
    paths = _closure(g, inverse)
    accepted = [pair for pair in pairs if pair in paths or (
        not plus and pair[0] == pair[1] and pair[0] in g.nodes)]
    require([pair for pair in pairs if model.answers[pair]] == accepted, "unstable bag")
    if weights:
        left, right = weights
        expected = sum(left[s] * right[t] for s, t in set(accepted))
        require(model.folded_count(left, right) == expected, "wrong weight")
        stats["weighted"] += 1
    raw = _raw(g, pairs, plus, inverse, seats)
    _transport(raw, model, g.orient(inverse), pairs, seats, stats)


def exhaustive(literal=False):
    domain = range(3)
    pairs = list(product(domain, repeat=2))
    weights = ({0: 2, 1: 3, 2: 1}, {0: 5, 1: 7, 2: 4})
    stats = Counter()
    for mask in range(1 << len(pairs)):
        edges = [pair for j, pair in enumerate(pairs) if mask & (1 << j)]
        g = graph.Graph(domain, edges + edges)
        for inverse, plus in product((False, True), repeat=2):
            if literal:
                _case(g, pairs, stats, plus=plus, inverse=inverse, seats=None, weights=weights, literal=True)
                continue
            for seats in (0, None):
                _case(g, pairs, stats, plus=plus, inverse=inverse, seats=seats, weights=weights)
            for v in domain:
                # Distinct endpoint union of size two, plus nonempty self tests.
                u = (v + 1) % 3
                bag = [(v, u), (v, v), (u, v), (v, u), (u, u)]
                _case(g, bag, stats, plus=plus, inverse=inverse, seats=1)
                _case(g, [(v, v)] * 2, stats, plus=plus, inverse=inverse, seats=2)
    return stats


def clipped(m):
    """The only common early exterior has an earlier endpoint twin."""
    e, h = 0, 1
    u, v = range(2, 2 + m), range(2 + m, 2 + 2 * m)
    s, t = 2 + 2 * m, 3 + 2 * m
    edges = [*product([s, *v], (e, h)), *product((e, h), [*u, t])]
    edges += [(z, z) for z in [*u, *v]]
    return graph.Graph(range(t + 1), edges), [(s, t), (s, e)]


def paired_regression(k):
    """The first projected pair resolves too soon to load both useful prefixes."""
    if k < 4:
        raise ValueError("need at least four slots")
    fresh = iter(range(10 * k))
    w = list(islice(fresh, k - 2))
    x = next(fresh)
    c = list(islice(fresh, k - 3))
    b, t = next(fresh), next(fresh)
    d = list(islice(fresh, k - 2))
    z = list(islice(fresh, k - 1))
    a, s = next(fresh), next(fresh)
    edges = [(s, v) for v in [x, *c, b, t]]
    edges += list(product([*d, a], (t, x)))
    edges += [(u, b) for u in z] + [(a, v) for v in w]
    # Distinguish every signature except the incoming roles of x and t.
    extra = [(u, 1, u) for u in range(s + 1) if u not in (x, t)] + [(x, 2, s)]
    return graph.Graph(range(s + 1), edges), [(s, t), (s, b), (a, t)], extra


def _changed_order(m):
    """Direct lookup costs one from either side only in the original order."""
    n = 2 * m
    g = graph.Graph(range(n), [(0, 1)] + [(0, x) for x in range(2, m + 1)]
                    + [(x, 1) for x in range(m + 1, n)])
    return g, [(0, 1)], [(v, 1, v) for v in g.nodes]


def _lost_meeting(m):
    """Each direction first reaches the same hub, followed by private leaves."""
    s, t = 2 * m + 1, 2 * m + 2
    g = graph.Graph(range(t + 1), [(s, 0), (0, t)] + [(s, x) for x in range(1, m + 1)]
                    + [(x, t) for x in range(m + 1, s)])
    return g, [(s, t)], [(v, 1, v) for v in g.nodes]


def _independent_roles(k):
    leaders = range(k)
    n = k + k * k
    outgoing = [*leaders, *(i for i, _ in product(leaders, repeat=2))]
    incoming = [*leaders, *(j for _, j in product(leaders, repeat=2))]
    return graph.Graph(range(n), [(s, t) for s, t in product(range(n), repeat=2)
                                  if outgoing[s] == incoming[t]])


def _charged(model):
    forward = set().union(*(set(t.steps) for t in model.forward.values()))
    reverse = set().union(*(set(t.steps) for t in model.reverse.values()))
    return len(forward), len(reverse)


def capacities():
    """Compare two exact finite-capacity solvers with repeats in service order."""
    from bench.vldb.crj.eviction import offline

    def price(stream, certs, h):
        result = offline.dynamic(stream, certs, h)
        require(result == offline.calendar(stream, certs, h), "calendar disagrees")
        return result

    stats = Counter()
    pairs = list(product(range(3), repeat=2))
    rows = [(0, 0), (0, 1), (1, 0), (1, 1), (0, 1)]
    for mask in range(1 << len(pairs)):
        g = graph.Graph(range(3), [pair for j, pair in enumerate(pairs) if mask & (1 << j)])
        for plus in (False, True):
            for seats in (0, 1, None):
                raw = _raw(g, rows, plus, False, seats)
                model = Projection(g, rows, plus=plus, seats=seats)
                grouped = [model.key(*pair) for pair in rows if raw[pair] != cut.FREE]
                for h in (1, 2, 4):
                    a = price(rows, raw, h)
                    b = price(grouped, model.certs, h)
                    stats["instances"] += 1
                    if a is None:
                        stats["newly_feasible" if b is not None else "neither"] += 1
                    else:
                        require(b is not None and b <= a, "dynamic cost increase")
                        stats["strict" if b < a else "equal"] += 1
    return stats


class TransferTests(unittest.TestCase):

    def test_fixed_capacity(self):
        self.assertEqual(capacities(), {
            "instances": 9216, "equal": 5141, "neither": 2803, "strict": 1079, "newly_feasible": 193,
        })

    def test_literal_meetings(self):
        self.assertEqual(exhaustive(literal=True), {
            "batches": 2048, "weighted": 2048, "prefixes": 81408, "corners": 34048,
            "strict": 928, "posting_strict": 610, "online_worse": 0,
        })
        for m in (2, 10, 64, 256):
            # A class overlap is visible before the shared literal.
            u = range(2, m + 2)
            v = range(m + 2, 2 * m + 2)
            z, s, t = 2 * m + 2, 2 * m + 3, 2 * m + 4
            edges = [(s, w) for w in [0, *u, z]] + [(w, t) for w in [1, *v, z]]
            g = graph.Graph(range(t + 1), edges + [(w, w) for w in [*u, *v]])
            pairs = [(s, t)]
            self.assertEqual(costs(Projection(g, pairs).certs)[0], 2)
            self.assertEqual(costs(Projection(g, pairs, literal=True).certs)[0], 2 * m + 4)
            self.assertEqual(costs(_raw(g, pairs, True, False, None))[0], 2 * m + 4)

            # Opposite orders retain two different twins.
            v, u = range(m), range(m + 2, 2 * m + 2)
            e, h = m, m + 1
            edges = [(s, w) for w in [e, h, *u]] + [(w, t) for w in [*v, e, h]]
            g = graph.Graph(range(t + 1), edges + [(w, w) for w in [*u, *v]])
            for row in g.reverse.values():
                row.reverse()
            self.assertEqual(costs(Projection(g, pairs).certs)[0], 2)
            self.assertEqual(costs(Projection(g, pairs, literal=True).certs)[0], m + 3)
            self.assertEqual(costs(_raw(g, pairs, True, False, None))[0], 3)

    def test_all_three_vertex_graphs(self):
        self.assertEqual(exhaustive(), {
            "batches": 16384, "weighted": 4096, "prefixes": 366336, "corners": 112568,
            "strict": 3494, "posting_strict": 2054, "online_worse": 0,
        })

    def test_effect_of_merging_both_root_roles(self):
        for n in (1, 3, 12, 48):
            pairs = list(product(range(n), repeat=2))
            g = graph.Graph(range(n), pairs)
            model = Projection(g, pairs)
            self.assertEqual(costs(model.certs), (1, 2))
            self.assertEqual(costs(_raw(g, pairs, True, False, None))[0], 2 * n - 1)
            self.assertEqual(costs(_raw(g, pairs, True, False, 0))[0], n * n)
            self.assertEqual(_charged(model), (2, 2))

    def test_same_class_free_and_nonfree_pairs(self):
        # 3 is isolated but present. 4 is absent. 0 and 1 are twins with cycles.
        left = {0: 3, 1: 2, 2: 7, 3: 2, 4: 11}
        right = {0: 1, 1: 2, 2: 3, 3: 5, 4: 13}
        pairs = list(product(left, right))
        for g in (graph.Graph(range(4), list(product(range(2), repeat=2))),
                  graph.Graph(range(4), []), graph.Graph(range(4), [], predicate_known=False)):
            for plus, inverse, seats in product((False, True), (False, True), (0, 2, None)):
                _case(g, pairs, Counter(), plus=plus, inverse=inverse, seats=seats, weights=(left, right))
        g = graph.Graph(range(4), list(product(range(2), repeat=2)))
        self.assertEqual(Projection(g, pairs).folded_count(left, right), 15)
        self.assertEqual(Projection(g, pairs, plus=False).folded_count(left, right), 46)
        self.assertEqual(costs(Projection(g, [(0, 0)]).certs), (1, 2))
        self.assertEqual(costs(Projection(g, [(0, 0)], plus=False).certs), (0, 0))

    def test_q_edges_can_need_q_squared_markers(self):
        for k in (2, 4, 8):
            g = _independent_roles(k)
            model = Projection(g, [(0, 1)])
            self.assertEqual(_charged(model), (k * k + k, k * k + k))
            self.assertTrue(model.answers[0, 1])

    def test_order_and_meeting_rule_are_material(self):
        for m in (3, 10, 64, 256):
            g, batch, extra = _changed_order(m)
            self.assertEqual(costs(_raw(g, batch, True, False, None))[0], 1)
            changed = Projection(g, batch, other_predicates=extra, reverse_lists=True)
            self.assertEqual(costs(changed.certs)[0], m)
            g, batch, extra = _lost_meeting(m)
            self.assertEqual(costs(_raw(g, batch, True, False, None))[0], 2)
            direct = Projection(g, batch, seats=0, other_predicates=extra)
            self.assertEqual(costs(direct.certs)[0], m + 3)

    def test_losing_an_exterior_id(self):
        for m in (2, 3, 11, 256):
            g, pairs = clipped(m)
            for seats in (1, 2, m):
                raw = _raw(g, pairs, True, False, seats)
                lost = Projection(g, pairs, seats=seats, pins=0)
                restored = Projection(g, pairs, seats=seats)
                self.assertEqual(costs(raw), (4, 4))
                self.assertEqual(costs(lost.certs), (m + 3, 2 * (m + 3)))
                self.assertEqual(costs(restored.certs), (4, 4))
                self.assertEqual(lost.answers, restored.answers)

    def test_online_can_pay_almost_twice_as_much(self):
        for k in (4, 8, 16, 32, 64, 256):
            g, batch, extra = paired_regression(k)
            for seats in (0, None):
                model = Projection(g, batch, seats=seats, other_predicates=extra)
                raw = _raw(g, batch, True, False, seats)
                self.assertEqual(costs(raw), (2 * k - 1, 2 * k))
                self.assertEqual(costs(model.certs), (2 * k - 2, 4 * k - 6))
                if k <= 8:
                    self.assertEqual(cut.brute_force(raw).cost, 2 * k - 1)
                    self.assertEqual(cut.brute_force(model.certs).cost, 2 * k - 2)


if __name__ == "__main__":
    unittest.main()
