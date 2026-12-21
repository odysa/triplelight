"""Compare tiny full tapes, test the pack verifier, and replay the public panels."""

from collections import Counter
import gzip
from itertools import product
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from bench.vldb.crj.oracle import cut, graph
from . import role_prices
from .role_native import matrices
from .role_arrays import ROW
from .role_costs import paired, solve, verify
from .role_prefixes import Mask, Projection, costs
from .test_role_prefixes import _embedding, paired_regression


def _steps(certs, early):
    x, y = Counter(), Counter()
    for (s, t), cert in sorted(certs.items()):
        while not cert.decided(x[s], y[t]):
            x[s] += 1
            if early and cert.decided(x[s], y[t]):
                break
            y[t] += 1
    return sum(x.values()) + sum(y.values())


class CostTests(unittest.TestCase):
    def test_corners_against_exhaustive_vectors(self):
        choices = [cut.Certificate.witnesses(1, 3), cut.Certificate.witnesses(2, 1),
                   cut.Certificate.witnesses(3, 3, [(1, 2), (2, 1)])]
        for controls in product(choices, repeat=4):
            certs = dict(zip(product(range(2), repeat=2), controls))
            self.assertEqual(verify(certs, solve(certs)), cut.brute_force(certs).cost)
            for early in (False, True):
                self.assertEqual(paired(certs, early), _steps(certs, early))

    def test_reject_collisions_and_inconsistent_prices(self):
        cells = {(i, 0): cut.Certificate.witnesses(2, 2) for i in (0, 1)}
        proof = solve(cells)
        self.assertEqual(verify(cells, proof), 2)
        for bad in (
            dict(forward=[0, 0], reverse=[1]),
            dict(pack=[[0, 0, 2, 2, 1]]),
            dict(pack=[[0, 0, 1, 2, 2]]),
            dict(forward=[2, 2], reverse=[0], pack=[[i, 0, 2, 2, 2] for i in (0, 1)]),
        ):
            with self.assertRaises(ValueError):
                verify(cells, proof | bad)

    def test_unbalanced_fan(self):
        # Closing on the first forward proof can postpone the shared reverse event.
        for n in (4, 257):
            cells = {(i, 0): cut.Certificate.witnesses(1, 1) for i in range(n)}
            self.assertEqual(verify(cells, solve(cells)), 1)
            self.assertEqual(paired(cells, True), n)
            self.assertEqual(paired(cells), 2)

    def test_all_prices_without_reoptimizing(self):
        path = role_prices.DEFAULT
        result = role_prices.verify(json.loads(gzip.decompress(path.read_bytes())))
        self.assertEqual(result, json.loads(path.with_name("prices.json").read_bytes()))
        cases = [m for v in result["graphs"].values() for m in v["modes"].values()]
        self.assertEqual(len(cases), 30)
        self.assertEqual(sum(c["corners"] for c in cases), 22998)
        self.assertEqual(sum(c[k]["packs"] for c in cases for k in ("direct", "literal")), 15620)

    def test_refinement_and_independent_counters(self):
        checks = 0
        comparisons = 0
        for yago in (False, True):
            summaries = []
            for joint in (False, True):
                evidence = list(matrices(yago, joint))
                checks += sum(len(attempts) for _, _, _, attempts in evidence)
                path = role_prices.archive(yago, joint)
                name = "joint-prices.json" if joint else "prices.json"
                summaries.append(json.loads(path.with_name(name).read_bytes())["graphs"])
            roles, joint = summaries
            for name, row in roles.items():
                a, b = row["modes"], joint[name]["modes"]
                self.assertEqual(a["Raw"], b["Raw"])
                for mode, rule in product(role_prices.MODES[1:], ("direct", "literal")):
                    self.assertLessEqual(a[mode][rule]["optimum"], b[mode][rule]["optimum"])
                    comparisons += 1
        self.assertEqual((checks, comparisons), (650, 130))

    def test_paired_work_can_increase_under_coarsening(self):
        for k in (4, 8, 64, 256):
            g, pairs, extra = paired_regression(k)
            for cells, live in product((False, True), ("charge", "global", "predicate")):
                args = dict(other_predicates=extra, literal=True, mask=Mask(cells, live))
                fine = Projection(g, pairs, joint=True, **args)
                coarse = Projection(g, pairs, joint=False, **args)
                self.assertEqual(costs(fine.certs), (2 * k - 1, 2 * k))
                self.assertEqual(costs(coarse.certs), (2 * k - 2, 4 * k - 6))


class _All(Mask):
    """Charge every neighbor on the first expansion of a role class."""

    def _keep(self, row, *unused):
        yield from row


def _reference(rows):
    # Compute positive distances by repeated relaxation before sampling.
    p = 0
    terms = {x for s, _, t in rows for x in (s, t)}
    edges = [(s, t) for s, pred, t in rows if pred == p]
    d = {pair: 1 for pair in edges}
    for t in sorted(terms):
        for a, b in product(terms, repeat=2):
            if (a, t) in d and (t, b) in d:
                d[a, b] = min(d[a, t] + d[t, b], d.get((a, b), len(terms) + 1))
    points = [edges[len(edges) * i // 16] for i in range(16)]
    left = [[x, 1 + i % 3] for i, (x, _) in enumerate(points)]
    right = [[y, 1 + i % 5] for i, (_, y) in enumerate(points)]
    left = sorted(left + left[:1])
    right = sorted(right + right[:1])
    ds = [[d.get((s, t), 0) for t, _ in right] for s, _ in left]
    weights = [u * v for s, u in left for t, v in right if (s, t) in d]
    packet = dict(schema="ordered-positive-17-v1", outer="left", rows=len(rows),
                  predicate=p, predicate_edges=len(edges), left=left, right=right,
                  distance=ds, pairs=len(weights), positive=sum(weights))
    pairs = list(dict.fromkeys((s, t) for s, _ in left for t, _ in right))
    return packet, graph.Graph(terms, edges), pairs


def _ranks(keys):
    rows, cols = {}, {}
    for x, y in keys:
        yield rows.setdefault(x, len(rows)), cols.setdefault(y, len(cols))


def _mapped(adj, roots, owner, end, tapes):
    return {v: _embedding(v, adj, owner, end, tapes[owner[v]], set(), None)[0]
            for v in roots}


class ProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.path = Path(directory.name)
        cls.binary = cls.path / "role-events"
        src = Path(__file__).with_name("role_events.rs")
        subprocess.run(["rustc", "--edition=2021", "-O", "-D", "warnings",
                        str(src), "-o", str(cls.binary)], check=True)

    def _check(self, rows, count, joint=False):
        path = self.path / "rows.bin"
        path.write_bytes(b"".join(ROW.pack(*r) for r in rows))
        cmd = [self.binary, path, "0"]
        if joint:
            cmd.append("--joint")
        events = subprocess.check_output(cmd).decode("ascii")
        packet, g, pairs = _reference(rows)
        extra = [r for r in rows if r[1] != 0]
        masks = dict(Group=_All(), Coalesced=Mask(True), Cells=Mask(True, "global"),
                     Marks=Mask(False, "global"), Predicate=Mask(False, "predicate"))
        raw = graph.offline(g, pairs, True, False).meeting
        for mode, rules in role_prices.profiles(events, packet):
            if mode == "Raw":
                expected = raw
            else:
                model = Projection(g, pairs, literal=True, other_predicates=extra,
                                   mask=masks[mode], joint=joint)
                expected = model.certs
                self._corners(model, g, raw, count)
            numbered = dict(zip(_ranks(expected), expected.values()))
            self.assertEqual(rules["literal"], numbered)
            count["matrices"] += 1
            count["entries"] += len(expected)

    def _corners(self, m, g, raw, count):
        left = _mapped(g.forward, {s for s, _ in raw}, m.source, m.target, m.forward)
        right = _mapped(g.reverse, {t for _, t in raw}, m.target, m.source, m.reverse)
        for (s, t), c in raw.items():
            src, dst = m.key(s, t)
            projected = m.certs[src, dst]
            a, b = projected.points[-1][0], projected.points[0][1]
            xs, ys = left[s], right[t]
            inside = []
            for x, y in c.points[1:-1]:
                self.assertGreater(xs[x], xs[x - 1])
                self.assertGreater(ys[y], ys[y - 1])
                if xs[x] < a and ys[y] < b:
                    inside.append((xs[x], ys[y]))
                else:
                    count["clips"] += 1
            self.assertEqual(projected.points, ((0, b), *inside, (a, 0)))
            if (s, t) == (src, dst):
                image = tuple((xs[x], ys[y]) for x, y in c.points)
                self.assertEqual(projected.points, image)
                count["canonical"] += 1

    def test_all_three_term_graphs_and_mixed_predicates(self):
        self._graphs(False)

    def test_joint_graphs(self):
        self._graphs(True)

    def _graphs(self, joint):
        count = Counter()
        pairs = list(product(range(3), repeat=2))
        for bits in range(1, 512):
            rows = [(x, 0, y) for i, (x, y) in enumerate(pairs) if bits & (1 << i)]
            self._check(rows, count, joint)
            self._check(sorted(rows + [(2, 1, 2)]), count, joint)
        self._check([(1, 0, 0), (1, 0, 2), (3, 0, 0), (3, 0, 1), (3, 0, 2)], count, joint)
        if joint:
            self.assertEqual(count, dict(matrices=6138, entries=42261, clips=265, canonical=35055))
        else:
            self.assertEqual(count, dict(matrices=6138, entries=38511, clips=995, canonical=31305))


if __name__ == "__main__":
    unittest.main()
