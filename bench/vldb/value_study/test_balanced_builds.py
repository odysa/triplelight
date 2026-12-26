"""Offline checks for balanced ingestion, the public tables and their failure gates."""
from collections import Counter
import csv
from decimal import Decimal
from fractions import Fraction
import gzip
from itertools import combinations, permutations
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import balanced_builds as audit
import balanced_builds_pack as export

ARCHIVE = "a86bc95f7a57fcd364c942fafa64fbf28691a47660609de332516f622ec9cd37"


def packet():
    return audit.unpack(audit.read(audit.OUT / "records.json.gz", ARCHIVE), audit.RECORD)


def rows(name):
    table = audit.read(audit.OUT / (name + ".tsv")).decode().splitlines()
    return list(csv.DictReader(table, delimiter="\t"))


class Evidence(unittest.TestCase):
    def test_public_and_export(self):
        audit.verify(audit.OUT, ARCHIVE)
        data = packet()
        products = export.package(data)
        raw = products.pop("records.json.gz")
        self.assertEqual(audit.unpack(raw, audit.RECORD), data)
        for name, content in products.items():
            self.assertEqual(content, audit.read(audit.OUT / name))

    def test_assignment_balance(self):
        chart = packet()["metadata"]["design"]
        self.assertEqual(chart["blocks"], [1, 6, 7, 3, 5, 0, 4, 2])
        warmup, *blocks = chart["schedule"]
        self.assertEqual(warmup, ["main"])
        for column in zip(*blocks):
            self.assertCountEqual(column, audit.WRITERS)
        self.assertCountEqual([p for b in blocks for p in zip(b, b[1:])], permutations(audit.WRITERS, 2))
        for a, b in combinations(audit.WRITERS, 2):
            self.assertEqual(sum(row.index(a) < row.index(b) for row in blocks), 4)
        signs = [0, 1, -1, 2, -2, 3, -3, 4]
        for i, block in zip(chart["blocks"], blocks):
            self.assertEqual(block, [chart["labels"][(i + sign) % 8] for sign in signs])

    def test_mirrored_drift(self):
        chart = packet()["metadata"]["design"]["schedule"]
        pairs = audit.mirrors(chart)
        self.assertEqual(pairs, [(1, 5), (2, 8), (3, 4), (6, 7)])
        for a, b in combinations(audit.WRITERS, 2):
            def observed(i):
                gap = chart[i].index(b) - chart[i].index(a)
                return Fraction(11, 10) * Fraction(101, 100) ** gap

            for i, j in pairs:
                self.assertEqual(audit.mirror_ratio(observed(i), observed(j)), "1.100000")
        chart[1] = chart[2]
        with self.assertRaisesRegex(ValueError, "mirror coverage"):
            audit.mirrors(chart)

    def test_denominators(self):
        builds = rows("builds")
        self.assertEqual(len(builds), 65)
        self.assertEqual(Counter(r["scored_here"] for r in builds), {"0": 1, "1": 64})
        self.assertEqual(builds[0]["arm"], "main")
        self.assertEqual(sum(int(r["build_ns"]) for r in builds), 133_546_558_543)
        self.assertEqual(sum(int(r["verify_ns"]) for r in builds), 59_503_968_210)
        self.assertTrue(all(r["build_status"] == r["verify_status"] == "ok" for r in builds))
        self.assertEqual([r["arm"] for r in rows("earlier")], list(audit.PRIOR + audit.PRIOR[::-1]))
        self.assertTrue(all(r["scored_here"] == "0" for r in rows("earlier")))
        groups, earlier = audit.checked(packet())
        self.assertEqual([len(g) for g in groups.values()], [8] * 8)
        self.assertEqual([len(g) for g in earlier.values()], [2] * 10)
        self.assertNotIn("source", earlier)

    def test_all_effects_from_exported_builds(self):
        cost = {(r["arm"], int(r["block"])): Decimal(r["build_ns"]) for r in rows("builds")}
        pairs = rows("pairs")
        self.assertCountEqual([(r["left"], r["right"]) for r in pairs], combinations(audit.WRITERS, 2))
        for r in pairs:
            times = sorted(cost[r["right"], i] / cost[r["left"], i] for i in range(1, 9))
            self.assertEqual(r["median"], f"{(times[3] + times[4]) / 2:.6f}")
            self.assertEqual((r["omit_one_min"], r["omit_one_max"]), (f"{times[3]:.6f}", f"{times[4]:.6f}"))
            self.assertEqual(int(r["slower"]), sum(t > 1 for t in times))
            for i, j in ((1, 5), (2, 8), (3, 4), (6, 7)):
                ratio = Decimal(r[f"mirror_{i}_{j}"])
                product = (cost[r["right"], i] * cost[r["right"], j]
                           / (cost[r["left"], i] * cost[r["left"], j]))
                half = Decimal("0.0000005")
                self.assertLessEqual((ratio - half) ** 2, product)
                self.assertGreaterEqual((ratio + half) ** 2, product)
        self.assertEqual(Counter(p["rule"] for p in pairs), {"inconclusive": 8, "slower": 3, "-": 17})
        paired = [r for r in pairs if r["scope"] == "planned"]
        self.assertEqual(Counter(x["paired_reversed"] for x in paired), {"0": 4, "1": 6, "-": 1})
        self.assertTrue(all(x["arm_reversed"] == x["paired_reversed"] for x in paired))

    def test_storage_and_rate(self):
        writers = {r["arm"]: r for r in rows("writers")}
        self.assertEqual(len(writers), 8)
        builds = rows("builds")
        for arm, row in writers.items():
            times = sorted(int(r["build_ns"]) for r in builds if r["arm"] == arm and r["scored_here"] == "1")
            rate = Decimal(2 * 9_207_080 * 10**9) / (times[3] + times[4])
            self.assertEqual(row["triples_s"], f"{rate:.3f}")
            size = sum(int(row[k]) for k in audit.COMPONENTS if row[k] != "-")
            self.assertEqual(int(row["store_B"]), size)
            self.assertEqual(row["B_per_triple"], f"{Decimal(size) / 9_207_080:.6f}")
        shared, separate = writers["lag-shared"], writers["lag-source"]
        self.assertEqual(int(separate["pos"]) - int(shared["pos"]), 7_677_654)
        for k in set(audit.COMPONENTS) - {"pos"}:
            self.assertEqual(shared[k], separate[k])

    def test_exact_rule(self):
        for edge, direction, step in [(95, "faster", -1), (105, "slower", 1)]:
            equal = Fraction(edge, 100)
            beyond = equal + Fraction(step, 10**25)
            self.assertEqual(audit.decision([equal] * 8), "inconclusive")
            self.assertEqual(audit.decision([beyond] * 7 + [1]), direction)
            self.assertEqual(audit.decision([beyond] * 6 + [1, 1]), "inconclusive")
        with self.assertRaisesRegex(ValueError, "eight pairs"):
            audit.decision([1] * 7)

    def test_disclosure(self):
        def visit(value):
            if isinstance(value, dict):
                self.assertFalse({"boot", "host", "machine", "start", "end", "query", "path",
                                  "command", "modes", "bindings", "kernel"}.intersection(value))
                for v in value.values():
                    visit(v)
            elif isinstance(value, list):
                for v in value:
                    visit(v)
            elif isinstance(value, str):
                self.assertNotIn("/", value)
                self.assertNotIn("\n", value)

        data = packet()
        visit(data)
        self.assertEqual(data["slots"][0]["start_ns"], 0)
        self.assertEqual(data["slots"][-1]["end_ns"], 193_708_092_250)

    def test_metadata_and_slot_tampering(self):
        changes = [
            (("metadata", "design", "labels", 0), "main", "assignment"),
            (("metadata", "design", "blocks", 0), 6, "assignment"),
            (("metadata", "design", "schedule", 1, 0), "main", "schedule"),
            (("metadata", "design", "settings", "lag-shared", 1), {}, "treatment"),
            (("metadata", "fixture", "distinct"), 9_207_079, "input"),
            (("metadata", "programs", "candidate", "revision"), "0"*40, "pins"),
            (("metadata", "scope", "reported_cli_failures"), 0, "pins"),
            (("slots", 0, "verify", "status"), "error", "outcome"),
            (("slots", 1, "slot"), 1, "order"),
            (("slots", 2, "build", "rc"), 1, "outcome"),
            (("slots", 2, "build", "pos_magic"), "RDFIDX18", "format"),
            (("slots", 2, "build", "files", "values"), 0, "inventory"),
            (("slots", 2, "build", "files", "extra"), 1, "inventory"),
            (("slots", 3, "build", "scratch_bytes"), 10**12, "samples"),
            (("slots", 4, "build", "peak_rss"), 0, "cost"),
            (("slots", 5, "build", "samples"), 0, "samples"),
            (("slots", 6, "build", "snapshot"), "RDFSNAP6", "format"),
            (("slots", 7, "start_ns"), 0, "clock"),
            (("slots", 8, "verify", "ns"), 10**13, "clock"),
            (("slots", 9, "raw_sha256"), "a"*64, "ledger"),
            (("slots", 64, "build", "manifest"), "0"*64, "drift"),
            (("earlier", 0, "arm"), "lag", "earlier order"),
            (("earlier", 1, "verify", "status"), "timeout", "outcome"),
        ]
        for path, value, message in changes:
            with self.subTest(path=path):
                data = packet()
                parent = data
                for name in path[:-1]:
                    parent = parent[name]
                parent[path[-1]] = value
                with self.assertRaisesRegex(ValueError, message):
                    audit.checked(data)

    def test_missing_start(self):
        for rows_name in ("slots", "earlier"):
            data = packet()
            data[rows_name].pop(0)
            with self.assertRaises(ValueError):
                audit.checked(data)

    def test_hidden_fields_and_digests(self):
        data = packet()
        data["extra"] = "secret"
        with self.assertRaisesRegex(ValueError, "unapproved"):
            export.package(data)
        with self.assertRaisesRegex(ValueError, "digest"):
            audit.unpack(gzip.compress(audit.encode(data)), audit.RECORD)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            audit.decode('{"rc":1,"rc":0}')
        with self.assertRaisesRegex(ValueError, "digest"):
            audit.verify(audit.OUT, "0"*64)

    def test_modified_summary(self):
        original = audit.read

        def changed(path, expected=None):
            raw = original(path, expected)
            return raw + b"\n" if path.name == "pairs.tsv" else raw

        with patch.object(audit, "read", changed), self.assertRaisesRegex(ValueError, "table drift"):
            audit.verify(audit.OUT)


if __name__ == "__main__":
    unittest.main()
