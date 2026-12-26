"""Independent direct execution, reachability and order checks."""
from collections import Counter, deque
from itertools import permutations, product
import unittest

from . import evaluate


def _replay(adj, order, goal, plus, slots):
    """Execute skips in a live FIFO, including when other vertices are pending.

    The tiny exhaustive graphs use an active domain containing every label.
    Their predicate is known exactly when the graph has at least one edge.
    """
    closed, owners, receipts, answers = set(), [], {}, {}
    words = {root: [] for root in order}
    edges = ends = 0
    for root in order:
        if not plus and root == goal:
            answers[root] = True
            continue
        if not any(adj.values()):
            answers[root] = False
            continue
        queue, seen, hit = deque([root]), {root}, False
        while queue and not hit:
            v = queue.popleft()
            if v in closed:
                continue
            previous = None
            for value in (*adj[v], None):
                key = (v, previous)
                words[root].append((v, previous, value))
                if receipts.setdefault(key, value) != value:
                    raise AssertionError("inconsistent physical cell")
                if value is None:
                    ends += 1
                    break
                edges += 1
                if value == goal:
                    hit = True
                    break
                if value not in seen:
                    seen.add(value)
                    queue.append(value)
                previous = value
        answers[root] = hit
        if not hit and root != goal and len(owners) < slots:
            owners.append(root)
            closed.update(seen)
            if goal in closed or any(y not in closed for v in closed for y in adj[v]):
                raise AssertionError("invalid closed set")
    return (edges, ends), receipts, tuple(owners), answers, words


def _counts(work):
    return work.edges, work.ends


def _residual(adj, words, publishers, goal):
    """Separate repeated winning prefixes from uncovered full postings."""
    covered = {v for root in publishers for v, _, _ in words[root]}
    complete = Counter()
    winning = Counter()
    for word in words.values():
        complete.update(v for v, _, y in word if y is None)
        if word and word[-1][2] == goal:
            winning[word[-1][0]] += 1
    repeated_hits = sum((count - 1) * (adj[v].index(goal) + 1) for v, count in winning.items())
    repeated_full = sum((count - 1) * (len(adj[v]) + 1)
                        for v, count in complete.items() if v not in covered)
    return repeated_hits + repeated_full


def _gates(n, h, positive, private_first=False):
    hub, goal = (1000 if private_first else 1), 2
    arcs = [(hub, 3 + i) for i in range(h)]
    rows = []
    for i in range(n):
        root = h + 3 + 4 * i
        arcs.extend(((root, hub), (root, root + 1), (root + 1, root + 2),
                     (root + 2, goal if i in positive else root + 3)))
        rows.append((root, goal))
    return arcs, rows


class Directional(unittest.TestCase):
    def test_closed_cycle_and_private_win(self):
        arcs = [(1, 3), (3, 4), (4, 3), (2, 3), (2, 5), (5, 9), (6, 3), (6, 7)]
        for reverse, inverse, plus in product((False, True), repeat=3):
            edges = [(v, u) for u, v in arcs] if reverse != inverse else arcs
            rows = [(9, s) if reverse else (s, 9) for s in (1, 2, 6, 3, 2, 7)]
            r = evaluate([*edges, edges[0]], rows, reverse=reverse, inverse=inverse, plus=plus)
            self.assertEqual(r.accepted, (False, True, False, False, True, False))
            self.assertEqual(_counts(r.plain), (13, 12))
            self.assertEqual(_counts(r.fixed.work), (8, 7))
            self.assertEqual(r.fixed.publisher_rows, (0,))
            self.assertEqual(r.best_one.publisher_rows, (2,))
            self.assertEqual(r.best_one.work.events, 14)
            self.assertEqual(r.best_one.work, r.distinct)
            self.assertIsNone(r.composable)

    def test_every_private_gate_pattern_and_both_neighbor_orders(self):
        n, h = 4, 3
        common = 2 * h + 1
        for mask, private_first in product(range(1 << n), (False, True)):
            positive = {i for i in range(n) if mask & (1 << i)}
            r = evaluate(*_gates(n, h, positive, private_first))
            k = len(positive)
            before = next((i for i in range(n) if i not in positive), n)
            private = 8 * n - 2 * k
            winning_share = h + 1 if private_first else common
            fixed = private + before * winning_share + (common if k < n else 0)
            self.assertEqual(r.accepted, tuple(i in positive for i in range(n)))
            self.assertEqual(r.plain.events, private + (n-k) * common + k * winning_share)
            self.assertEqual(r.fixed.work.events, fixed)
            self.assertEqual(r.fixed.work.edges, 4 * n + h * min(n, before + 1))
            self.assertEqual(r.distinct.events, private + (common if k < n else winning_share))
            self.assertEqual(r.best_one.work, r.distinct if k < n else r.plain)

    def test_all_positive_shared_prefix_is_not_a_negative_publisher(self):
        edges = [(10, 1), (10, 20), (11, 1), (11, 21), (1, 2), (1, 3), (1, 4)]
        r = evaluate(edges, [(10, 4), (11, 4)], composable=2)
        self.assertEqual(r.accepted, (True, True))
        self.assertEqual((r.plain.events, r.distinct.events), (12, 9))
        self.assertEqual(r.fixed.work, r.plain)
        self.assertEqual(r.best_one, r.composable)
        self.assertEqual(r.best_one.publisher_rows, ())

    def test_unrelated_first_publisher(self):
        arcs, rows = _gates(3, 2, set())
        r = evaluate([*arcs, (100, 101)], [(101, 2), *rows])
        self.assertEqual((r.fixed.work.events, r.best_one.work.events), (40, 30))
        self.assertEqual(r.best_one.work, r.distinct)

    def test_largest_closure_has_no_reuse(self):
        arcs = [(10, y) for y in range(5)] + [(11, 5), (12, 5)]
        r = evaluate(arcs, [(10, 99), (11, 99), (12, 99)])
        self.assertEqual(r.fixed.work, r.plain)
        self.assertEqual(r.best_one.publisher_rows, (1,))
        self.assertEqual(r.best_one.work.events, r.plain.events - 1)

    def test_shared_complete_postings_outside_all_certificates(self):
        # All positive branches have separate winning vertices. An unrelated
        # negative still cannot save even one of the repeated hub postings.
        arcs, rows = _gates(4, 7, set(range(4)))
        r = evaluate([*arcs, (100, 101)], [(101, 2), *rows], composable=9)
        self.assertEqual(r.best_one, r.composable)
        self.assertEqual(r.composable.work, r.plain)
        self.assertEqual(r.plain.events - r.distinct.events, 3 * 15)

    def test_positive_before_publication_and_duplicate_positions(self):
        # Root 3 reaches the target after touching 2. Root 1 cannot erase
        # that first payment retroactively. A repeated row pays no extra.
        r = evaluate([(1, 2), (3, 2), (3, 4), (4, 9)],
                     [(3, 9), (3, 9), (1, 9), (2, 9)])
        self.assertEqual(r.accepted, (True, True, False, False))
        self.assertEqual((r.plain.events, r.fixed.work.events, r.best_one.work.events), (9, 8, 7))
        self.assertEqual(r.fixed.publisher_rows, (2,))
        self.assertEqual(r.best_one.publisher_rows, (2,))
        self.assertEqual(r.best_one.work, r.distinct)

    def test_domain_and_nonempty_return(self):
        pairs = [(1, 1), (3, 1)]
        plus = evaluate([(1, 2), (3, 1)], pairs)
        self.assertEqual(plus.accepted, (False, True))
        self.assertEqual(plus.fixed.publisher_rows, ())
        self.assertEqual(plus.plain.events, 4)
        self.assertEqual(evaluate([(1, 2), (2, 1)], [(1, 1)]).accepted, (True,))
        for active in (False, True):
            r = evaluate([], pairs, domain=[1] if active else [], plus=False, predicate_known=False)
            self.assertEqual(r.accepted, (active, False))
            self.assertEqual(r.fixed.publisher_rows, ())
            self.assertEqual(r.plain.events, 0)

    def test_known_empty_relation_still_delivers_ends(self):
        rows = [(9, 9), (3, 9), (3, 9), (4, 9)]
        for known in (True, False):
            r = evaluate([], rows, plus=False, predicate_known=known, domain=(3, 4, 9))
            self.assertEqual(r.accepted, (True, False, False, False))
            self.assertEqual(r.fixed.publisher_rows, (1,) if known else ())
            self.assertEqual(_counts(r.plain), (0, 2 if known else 0))

    def test_invalid_inputs(self):
        for rows in ([], [(1, 2), (1, 3)], [(None, 3)], [(1, True)]):
            with self.assertRaises(ValueError):
                evaluate([], rows)
        for options in (dict(predicate_known=False), dict(plus=1), dict(composable=-1),
                        dict(composable=True)):
            with self.assertRaises(ValueError):
                evaluate([(1, 2)], [(1, 2)], **options)


class Composable(unittest.TestCase):
    def test_tied_costs_redundant_publishers_and_empty_budget(self):
        # Rows 0 and 2 can save two sink ends. Rows 3 and 4 can save
        # one edge and one end. The tie therefore matters to the split.
        edges = [(10, 1), (10, 2), (11, 1), (11, 2), (20, 3), (21, 3), (3, 3)]
        rows = [(v, 99) for v in (10, 10, 11, 20, 21)]
        r = evaluate(edges, rows, composable=0)
        self.assertEqual(r.composable.publisher_rows, ())
        self.assertEqual(r.composable.work, r.plain)
        self.assertEqual(_counts(r.best_one.work), (8, 8))
        swapped = evaluate(edges, rows[3:] + rows[:3])
        self.assertEqual(_counts(swapped.best_one.work), (7, 9))
        for k, positions in ((1, (0,)), (2, (0, 3)), (3, (0, 2, 3)), (9, (0, 2, 3, 4))):
            plan = evaluate(edges, rows, composable=k).composable
            self.assertEqual(plan.publisher_rows, positions)
            self.assertEqual(plan.work, r.best_one.work if k == 1 else r.distinct)

    def test_fully_covered_root_can_still_fill_a_slot(self):
        # Any one root in this cycle establishes the whole closure. The
        # second publication has zero marginal gain and no paid events.
        r = evaluate([(1, 2), (2, 1)], [(2, 9), (2, 9), (1, 9)], composable=2)
        self.assertEqual(r.best_one.publisher_rows, (0,))
        self.assertEqual(r.composable.publisher_rows, (0, 2))
        self.assertEqual(r.composable.work, r.best_one.work)
        self.assertEqual(r.distinct.events, 4)

    def test_incidence_and_strict_greedy_loss(self):
        # Parallel undirected edges have distinct sink IDs. No repeated triples.
        for links, best1, best2, greedy_cost in (
            ([(1, 2), (2, 3), (3, 4), (4, 1)], 18, 16, 16),
            ([(1, 2), (1, 2), (1, 3), (1, 3), (2, 4), (3, 5)], 25, 23, 24),
        ):
            n = max(max(e) for e in links)
            arcs = [(v, 100 + j) for j, edge in enumerate(links) for v in edge] + [(99, 99)]
            rows = [(s, 99) for s in range(1, n + 1)]
            r = evaluate(arcs, rows, composable=2)
            self.assertEqual(r.plain.events, n + 4 * len(links))
            self.assertEqual(r.distinct.events, n + 3 * len(links))
            self.assertEqual((r.best_one.work.events, r.composable.work.events), (best1, best2))
            remaining = list(links)
            for _ in range(2):
                v = max(range(1, n + 1), key=lambda x: sum(x in edge for edge in remaining))
                remaining = [edge for edge in remaining if v not in edge]
            self.assertEqual(r.distinct.events + len(remaining), greedy_cost)

    def test_every_three_node_graph_and_pivot_order(self):
        vertices = (1, 2, 3)
        orders = tuple(permutations(vertices))
        for bits in range(512):
            edges = {(u, v) for i, (u, v) in enumerate(product(vertices, repeat=2)) if bits & (1 << i)}
            adj = {x: tuple(sorted(y for u, y in edges if u == x)) for x in vertices}
            # Independent strict transitive closure, including cycles.
            paths = set(edges)
            for k in vertices:
                paths.update({(i, j) for i, j in product(vertices, repeat=2)
                              if (i, k) in paths and (k, j) in paths})
            for goal, plus in product(vertices, (False, True)):
                rows = [(s, goal) for s in (1, 2, 1, 3)]
                r = evaluate(edges, rows, plus=plus, domain=vertices,
                             predicate_known=bool(edges), composable=2)
                truth = {s: (s, goal) in paths or (not plus and s == goal) for s in vertices}
                self.assertEqual(r.accepted, tuple(truth[s] for s, _ in rows))
                plain, cells, _, _, unpruned = _replay(adj, vertices, goal, plus, 0)
                self.assertEqual(_counts(r.plain), plain)
                ends = sum(x is None for x in cells.values())
                self.assertEqual(_counts(r.distinct), (len(cells) - ends, ends))
                for slots, result in ((1, r.best_one), (2, r.composable)):
                    optimum = r.plain.events
                    prefix = tuple(rows[i][0] for i in result.publisher_rows)
                    preferred = prefix + tuple(s for s in vertices if s not in prefix)
                    self.assertIn(preferred, orders)
                    for order in orders:
                        cost, paid, owners, answers, words = _replay(adj, order, goal, plus, slots)
                        self.assertEqual(answers, truth)
                        self.assertEqual(paid, cells)
                        eligible = tuple(v for v in order if edges and v != goal and not truth[v])
                        self.assertEqual(owners, eligible[:slots])
                        covered = set()
                        for v in order:
                            self.assertEqual(words[v], [e for e in unpruned[v] if e[0] not in covered])
                            if v in owners:
                                covered.update(e[0] for e in unpruned[v])
                        if order == vertices and slots == 1:
                            self.assertEqual(_counts(r.fixed.work), cost)
                            self.assertEqual(tuple(rows[i][0] for i in r.fixed.publisher_rows), owners)
                        if order == preferred:
                            self.assertEqual(_counts(result.work), cost)
                            self.assertEqual(prefix, owners)
                        optimum = min(optimum, sum(cost))
                    self.assertEqual(result.work.events, optimum)
                    self.assertEqual(optimum - len(cells), _residual(adj, unpruned, prefix, goal))

    def test_every_four_root_three_sink_relation(self):
        # All four roots can publish. Independently enumerate every subset,
        # including sizes smaller than the limit and roots of degree zero.
        roots, goal = (90, 60, 20, 10), 0
        rows = [(s, goal) for s in (90, 60, 90, 20, 10)]
        positions = (0, 1, 3, 4)
        arcs = tuple(product(roots, (1, 2, 3)))
        for bits in range(1 << len(arcs)):
            edges = [(s, v) for i, (s, v) in enumerate(arcs) if bits & (1 << i)]
            edges.append((goal, goal))
            adj = {s: tuple(v for u, v in edges if u == s) for s in (*roots, 1, 2, 3, goal)}
            trials = []
            for mask in range(1 << len(roots)):
                selected = tuple(p for i, p in enumerate(positions) if mask & (1 << i))
                prefix = tuple(rows[p][0] for p in selected)
                order = prefix + tuple(s for s in roots if s not in prefix)
                cost, _, owners, _, _ = _replay(adj, order, goal, True, len(prefix))
                self.assertEqual(owners, prefix)
                trials.append((sum(cost), -len(prefix), selected, cost))
            for k in range(len(roots) + 1):
                expected = min(trial for trial in trials if len(trial[2]) <= k)
                r = evaluate(edges, rows, domain=roots, composable=k)
                self.assertEqual(r.composable.publisher_rows, expected[2])
                self.assertEqual(_counts(r.composable.work), expected[3])
                if k == 1:
                    self.assertEqual(r.composable, r.best_one)
