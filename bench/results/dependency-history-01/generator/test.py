"""Deterministic offline controls. No repository, engine or network access."""
from collections import defaultdict
from itertools import product
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check
import lineage as gen

import kit
import make

ROOT = None


def graph(edges, nodes=(0, 1, 2), roots=(0,)):
    return gen.Snapshot(frozenset(nodes), frozenset(roots), frozenset(edges), "-", "-")


class Controls(unittest.TestCase):
    def test_lock_resolution(self):
        manifest = b'''
[package]
name = "app"
[workspace]
members = [".", "crates/*"]
exclude = ["z"]
[workspace.dependencies]
member = {path = "crates/member"}
[patch.crates-io]
patch = {path = "z"}
'''
        lock = b'''
version = 4
[[package]]
name = "app"
version = "1"
dependencies = ["member", "lib 2.0.0 (registry+example)", "patch"]
[[package]]
name = "member"
version = "1"
dependencies = ["lib 1.0.0"]
[[package]]
name = "patch"
version = "1"
[[package]]
name = "lib"
version = "1.0.0"
source = "registry+example"
[[package]]
name = "lib"
version = "2.0.0"
source = "registry+example"
'''
        s = gen.parse(lock, manifest)
        self.assertEqual({k[0] for k in s.roots}, {"app", "member"})
        self.assertEqual(len(s.edges), 4)
        self.assertEqual(s.edges, gen.parse(lock.replace(b" (registry+example)", b""), manifest).edges)
        for wrong in (b"lib", b"missing", b"lib 1.0.0 (other)"):
            with self.assertRaises(ValueError):
                gen.parse(lock.replace(b"lib 1.0.0", wrong), manifest)
        with self.assertRaises(ValueError):
            gen.parse(lock, manifest.replace(b'exclude = ["z"]', b"exclude = []"))

    def test_graphs_and_covers(self):
        # Each of the 512 relations serves as both a directed graph and a bipartite demand.
        choices = list(product(range(3), repeat=2))
        f, r = [1, 9, 3], [8, 2, 6]
        for mask in range(512):
            edges = {e for i,e in enumerate(choices) if mask >> i & 1}
            d, _, _ = gen.oracle(graph(edges))
            self.assertEqual(d, check.fixed_point(edges))
            unit, weighted = gen.cover(edges, f, r)
            feasible = []
            for plan in range(64):
                if all(plan >> x & 1 or plan >> (3+y) & 1 for x,y in edges):
                    cost = sum(w for i,w in enumerate(f+r) if plan >> i & 1)
                    feasible.append((plan.bit_count(), cost))
            self.assertEqual(unit[:2], min(feasible))
            self.assertEqual(weighted[:2], min((w,k) for k,w in feasible))
            self.assertEqual(weighted[0], check.mincut(edges, dict(enumerate(f)), dict(enumerate(r))))
        self.assertEqual(gen.oracle(graph([(0,1), (1,0)]))[0][0,0], 2)
        self.assertNotIn((0,0), gen.oracle(graph([(0,1)]))[0])

    def test_retirement(self):
        old = graph([(0,2), (0,1), (1,2)])
        gone = graph([(0,1), (1,2)])
        missing = graph([(0,1)], nodes=(0,1))
        snapshots = [old, gone, old, gone, missing, gone]
        events, watched = {}, []
        for _, changes, groups in gen.panels(snapshots):
            events.update({k: action for k,_,action,_,_ in changes})
            watched.append([k for _,_,k in groups[-1][3] if events[k] == "drop"])
        self.assertEqual(watched, [[0], [], [2], [], []])
        self.assertEqual(gen.generate(snapshots), gen.generate(iter(snapshots)))

    def test_assignments_by_lifetime(self):
        # Independently reconstruct an entire ticket's lifetime, including retirements.
        table = lambda name: check.table(ROOT, name)
        states = [int(r["predicate"]) for r in table("history")]
        nodes, roots, edges = defaultdict(set), defaultdict(set), defaultdict(set)
        for r in table("packages"):
            p, x = int(r["predicate"]), int(r["package"])
            nodes[p].add(x)
            if int(r["workspace"]):
                roots[p].add(x)
        for line in (ROOT / "graph.nt").read_text().splitlines():
            x, p, y = [int(s.split(":")[-1][:-1]) for s in line.split()[:3]]
            edges[p].add((x,y))
        events, expected = [], {}
        current, standing = defaultdict(list), defaultdict(list)
        for t, (a,b) in enumerate(zip(states, states[1:]), 1):
            for sign,s,z in [("drop",a,b), ("add",b,a)]:
                review, alternate = [], []
                for u,v in sorted(edges[s] - edges[z]):
                    j = len(events)
                    events.append((j,t,sign,u,v))
                    review.extend((x,v,j) for x in sorted(roots[s]))
                    if {u,v} <= nodes[z]:
                        alternate.append((u,v,j))
                    if sign == "drop":
                        for future in states[t:]:
                            if (u,v) in edges[future] or not {u,v} <= nodes[future]:
                                break
                            standing[future].append((u,v,j))
                if sign == "add":
                    current[b] = review
                expected[f"review-{t:02d}-{sign}"] = s, review
                expected[f"alternate-{t:02d}-{sign}"] = z, alternate
        for t, p in enumerate(states[1:], 1):
            expected[f"monitor-{t:02d}-post"] = p, current[p] + standing[p]
        self.assertEqual([tuple(map(str, r)) for r in events], [tuple(r.values()) for r in table("events")])
        demands = defaultdict(list)
        for r in table("roster"):
            demands[r["case"]].append((int(r["x"]), int(r["y"]), int(r["event"])))
        for panel in table("panels"):
            p, rows = expected.pop(panel["case"])
            self.assertEqual((p, len(rows)), (int(panel["predicate"]), int(panel["slots"])))
            self.assertEqual(rows, demands.pop(panel["case"], []))
        self.assertFalse(expected or demands)

    def test_released_answers(self):
        jobs = check.inspect(ROOT)
        self.assertEqual((len(jobs), sum(map(len, jobs.values()))), (79, 1541))
        with TemporaryDirectory(dir=ROOT.parent.parent) as scratch:
            folder = Path(scratch)
            for case, hits in jobs.items():
                (folder / (case + ".json")).write_text(json.dumps(check.expected(hits)))
            check.validate(folder, jobs)
            key = "review-01-add"
            out = folder / (key + ".json")
            hits = jobs[key]
            for bad in (hits[:-1], hits[::-1], hits+hits[:1]):
                out.write_text(json.dumps(check.expected(bad)))
                with self.assertRaises(ValueError):
                    check.validate(folder, jobs)
            out.write_text(json.dumps(check.expected(hits)).replace("#integer", "#string"))
            with self.assertRaises(ValueError):
                check.validate(folder, jobs)
            out.unlink()
            with self.assertRaises(ValueError):
                check.validate(folder, jobs)


    def test_denominator_and_orientations(self):
        kit.audit(ROOT.parent)
        answers = json.loads((ROOT.parent / "inputs/answers.json").read_bytes())
        for case in ("review-07-add", "alternate-13-add", "monitor-13-post"):
            rows = answers["t-" + case]
            self.assertTrue(rows)
            self.assertEqual(rows, answers["i-" + case])
            self.assertNotEqual(rows, answers["v-" + case])
        ordered = answers["t-review-07-add"]
        self.assertGreater(len(ordered), len({(r["x"]["value"], r["y"]["value"]) for r in ordered}))
        bad = json.dumps({"head": {"vars": ["slot", "x", "y"]}, "results": {"bindings": ordered[::-1]}})
        with self.assertRaises(ValueError):
            make.check(bad.encode("ascii"), ordered)

    def test_anchor_counterexamples(self):
        plans = {r["case"]: r for r in check.table(ROOT, "plans")}
        def point(case):
            return tuple(int(plans[case][k]) for k in
                         ("f_count", "r_count", "f_work", "r_work", "unit_count", "unit_work", "min_work"))
        self.assertEqual(point("review-06-add"), (1, 42, 242, 831, 1, 242, 242))
        self.assertEqual(point("review-07-add"), (1, 3, 248, 19, 1, 248, 19))
        self.assertEqual(point("monitor-13-post"), (6, 8, 1011, 102, 2, 307, 102))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 test.py GENERATED_DIRECTORY")
    ROOT = Path(sys.argv[1]).resolve() / "data"
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Controls)
    result = unittest.TestResult()
    suite.run(result)
    for test, failure in result.errors + result.failures:
        print(test, failure, file=sys.stderr)
    if not result.wasSuccessful():
        sys.exit(1)
    print(result.testsRun, "control groups passed, including 512 directed graphs and demand sets")
