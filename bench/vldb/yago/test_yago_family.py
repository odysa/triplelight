"""Cross-check formula, external journals, compressed logical sweep and native receipts."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import unittest

from yago_family import WEIGHTED, ORDERS, read, probes_at, triple_order
from yago_native import NATIVE, POLICIES, extra_queries, sensitivity
from yago_oracle import count
from yago_receipts import FAMILIES, log, report, unpack
from yago_sweep import Certificate, PrefixMinimum, exhaustive, solve
from oracle.cut import FREE, minimum

ROOT = Path(__file__).resolve().parents[2] / "results/system-yago-v2"


class Sweep(unittest.TestCase):
    def test_six_monotone_shapes_each_pair(self):
        self.assertEqual(exhaustive(2), dict(height=2, staircases=6, vectors=9, trials=1296))

    def test_prefix_updates_match_explicit_suffixes(self):
        ys = [0, 2, 5, 9, 12]
        tree = PrefixMinimum(ys)
        expected = list(ys)
        for i, weight in [(1, 2), (2, 7), (4, 9), (0, 2), (2, 5), (1, 10), (3, 20)]:
            tree.activate(i, weight)
            for j in range(i, len(ys)):
                expected[j] -= weight
            self.assertEqual(tree.minimum(), min(zip(expected, ys)))

    def test_large_breakpoints_are_never_expanded(self):
        a = Certificate.witnesses(10**12, 10**12, [(5, 3), (8, 2)])
        b = Certificate.witnesses(10**12, 17, [(3, 8), (4, 3)])
        demands = {(0, 1): a, (0, 2): b, (1, 1): FREE, (1, 2): a}
        result, size = solve(demands, [1, 2])
        self.assertEqual(minimum(demands).cost, result.cost)
        self.assertEqual(size["levels"], 2 * 10**12)
        self.assertLessEqual(size["groups"], sum(len(c.points) for c in demands.values()))
        with self.assertRaises(ValueError):
            solve(demands, [1, 1])

    def test_archived_sweep_and_cut(self):
        cohort = ROOT / "family2"
        rect = log((cohort / "rectangles.jsonl").read_bytes())
        sweep = log((cohort / "sweep.jsonl").read_bytes())
        self.assertEqual(len(sweep), 20)
        mixed = Counter()
        for r, v in zip(rect, sweep):
            self.assertEqual((r["label"], r["nt"], r["targets"]), (v["label"], v["nt"], 2))
            self.assertEqual(r["optimum"], v["paired"]["cost"])
            self.assertLessEqual(v["all_interiors"]["cost"], r["optimum_label"])
            for model in ("paired", "all_interiors"):
                trial = v[model]
                self.assertEqual(sum(trial["reverse"]) + trial["forward"], trial["cost"])
                self.assertEqual(trial["levels"], r["forward"])
                self.assertLessEqual(trial["thresholds"], trial["groups"])
                if trial["cost"] < min(r["forward"], r["reverse"]):
                    mixed[model] += 1
                    self.assertGreater(min(sum(trial["reverse"]), trial["forward"]), 0)
        self.assertEqual(mixed, {"paired": 3, "all_interiors": 18})


class Ledger(unittest.TestCase):
    def test_primary_panel(self):
        summary = report(ROOT)
        self.assertEqual(summary, read(ROOT / "summary.json"))
        self.assertEqual(summary["family1"]["status"], {"ok": 561, "memory_limit": 17})
        self.assertEqual(summary["family2"]["status"], {"ok": 340})
        self.assertEqual(summary["family1"]["probe"]["retire"]["factors"], 28)
        self.assertEqual(summary["family2"]["probe"]["retire"]["factors"], 20)

    def test_independent_count_digest_and_order(self):
        first, second = (ROOT / name for name in FAMILIES)
        probes = probes_at(first)
        self.assertEqual(len(probes), 34)
        self.assertEqual(len(probes_at(second)), 20)
        self.assertEqual({k: probes[k] for k in ORDERS}, triple_order())
        prior = read(ROOT.parent / "system-yago-v1/compact/direct.json")
        direct = read(first / "direct.json")
        for key in WEIGHTED:
            self.assertEqual(direct[key], prior[key])
        for key in ORDERS:
            self.assertEqual(direct[key], count(34862))
        self.assertEqual(read(first / "manifest.json")["exceptions"], {"arq": {"typed-targets": "timeout"}, "ox": {}})
        self.assertEqual(read(second / "manifest.json")["exceptions"], {"arq": {}, "ox": {}})

    def test_memory_incident_preserves_all_prior_attempts(self):
        files = unpack(ROOT)
        plan = json.loads(files["native-family1/plan.json"])
        aliases = dict(zip(("stp", "spt", "tps", "sit", "tis"),
                           ("typed-targets", *ORDERS, *extra_queries())))
        names = {**probes_at(ROOT / "family1"), **extra_queries()}
        records = [row for n in range(1, 6) for row in log(files[f"pilot{n}/log.jsonl"])]
        self.assertEqual(Counter(r["status"] for r in records), {"ok": 23, "memory_limit": 20})
        schedule = [(policy, mode, mib, name) for policy, mode, mib, labels in sensitivity() for name in labels]
        self.assertEqual(len(schedule), len(records))
        for (policy, mode, mib, name), row in zip(schedule, records):
            self.assertEqual((row["mib"], row["mode"], row["flags"]), (mib, mode, POLICIES[policy]))
            self.assertEqual(row["binary"], plan["binaries"][NATIVE[mode]])
            self.assertEqual(aliases[row["label"]], name)
            self.assertEqual(row["sha256"], sha256(names[name].encode()).hexdigest())
            if row["status"] == "ok":
                self.assertEqual(row["typed"], count(34862))
        repeat = [r for i in range(len(list(sensitivity()))) for r in log(files[f"replayed/{i}/requests.jsonl"])]
        self.assertEqual([(r["sha256"], r["status"], r.get("typed")) for r in records],
                         [(r["sha256"], r["status"], r.get("typed")) for r in repeat])
        self.assertEqual(records[-1]["status"], "ok")
        self.assertEqual(records[-1]["mib"], 288)
        last = log(files["pilot5/retire-probe-288.memory.jsonl"])[0]
        self.assertEqual(last["peak_reserved_bytes"], 290467920)
        paths = log(files["pilot5/retire-probe-288.paths.jsonl"])[0]
        self.assertEqual((paths["events"], paths["pairs"], paths["rows"]), (119312, 1266660, 5066640))
        low = log(files["pilot1/paired-probe-128.memory.jsonl"])
        self.assertEqual([r["peak_reserved_bytes"] for r in low[:3]], [0, 9088512, 37778496])


if __name__ == "__main__":
    unittest.main()
