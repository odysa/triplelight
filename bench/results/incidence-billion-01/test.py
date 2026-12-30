"""Small rejection fixtures. These do not execute either database program."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare
import replay as r


class Portable(unittest.TestCase):
    def test_drivers(self):
        r.sources()
        for scope in r.SCOPES:
            compile(r.driver(scope), "capture.py", "exec")

    def test_directory(self):
        controls = {"relations": [dict(edges=3, centers=2, max_degree=2),
                                  dict(edges=4, centers=3, max_degree=2)]}
        records = [dict(zip(r.FIELDS, fields, strict=True)) for fields in [
            (1, "P106", 3, 3, 3, 3, 2, 2, 2, 2, 3, 2, 112, 96, 48, 48, 0, 264),
            (2, "P279", 4, 4, 4, 4, 2, 3, 2, 2, 4, 3, 112, 96, 48, 48, 264, 264),
        ]]
        with patch.object(r, "CAL", controls):
            _, largest, memberships, nav = r.predicates(records, 7, 2, 624)
            self.assertEqual((largest, memberships, nav), (4, 12, 192))
            for field, value in [
                ("rows", 0), ("pso_rows", 9), ("pos_rows", 9), ("observed_rows", 1),
                ("max_subject", 5), ("max_object", 3), ("memberships_s", 7),
                ("memberships_o", 7), ("property", "P106"), ("ordinal", 1), ("offset", 263),
                ("navigation_s", 72), ("navigation_o", 0), ("bytes_s", 104), ("length", 272),
            ]:
                broken = copy.deepcopy(records)
                broken[1][field] = value
                with self.subTest(field=field):
                    with self.assertRaises(ValueError):
                        r.predicates(broken, 7, 2, 624)
            with self.assertRaises(ValueError):
                r.predicates(records, 7, 2, 623)
        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "test.csv.gz"
            prepare.export(file, records)
            self.assertEqual(records, r.table(file))

    def test_residency(self):
        pages = (r.PINS["whole"]["bytes"] + 4095) // 4096
        row = dict(file="graph.seg", pages=pages, resident=0)
        ok = dict(state="cold", verified=True, pages=[row])
        self.assertEqual(pages, r.cache("whole", "check", ok))
        with self.assertRaises(ValueError):
            r.cache("whole", "check", dict(ok, pages=[dict(row, resident=1)]))
        with self.assertRaises(ValueError):
            r.cache("whole", "compare-POS", ok)
        with self.assertRaises(ValueError):
            r.cache("whole", "extract", ok)

    def test_build(self):
        original = r.read(r.HERE / "data/receipts.json")["build"]
        r.build(original)
        for key, value in (("limits", [r.ADDRESS_SPACE, -1]), ("feed", "0" * 64),
                           ("rect", "f" * 64), ("manifest_warnings", 0), ("tests_passed", 51)):
            with self.subTest(field=key), self.assertRaises(ValueError):
                r.build(dict(original, **{key: value}))
        for child in original["results"]:
            damaged = copy.deepcopy(original)
            damaged["results"][child]["exit"] = 1
            with self.subTest(child=child), self.assertRaises(ValueError):
                r.build(damaged)

    def test_compressed_table(self):
        rows = r.table(r.HERE / "data/smoke.csv.gz")
        with tempfile.TemporaryDirectory() as d:
            for i, (key, value) in enumerate((("property", "unknown"), ("length", "03"),
                                               ("rows", "-1"), ("bytes_s", ""))):
                path = Path(d) / f"{i}.csv.gz"
                prepare.export(path, [dict(rows[0], **{key: value}), rows[1]])
                with self.subTest(key=key), self.assertRaises(ValueError):
                    r.table(path)

    def test_ledger(self):
        data = r.read(r.HERE / "data/receipts.json")
        for scope in r.SCOPES:
            record = data["scopes"][scope]
            n = record["predicates"]
            for label in r.STAGES:
                job = record["stages"][label]
                r.stage(scope, label, job, n)
                for mutation in ("processes", "clock", "returncode", "reader", "approval",
                                 "proof", "coverage"):
                    bad = copy.deepcopy(job)
                    meter = bad["meter"]
                    if mutation == "processes":
                        meter["processes"].pop()
                    elif mutation == "clock":
                        meter["elapsed_ns"] += 1_000_001
                    elif mutation == "returncode":
                        meter["processes"][0]["returncode"] = 1
                    elif mutation == "reader":
                        bad["reader"]["rows"] -= 1
                    elif mutation == "approval":
                        bad["reader"]["ok"] = 1
                    elif mutation == "proof":
                        meter["match"] = {}
                    else:
                        meter["samples"] = 0
                    with self.subTest(scope=scope, label=label, mutation=mutation):
                        with self.assertRaises(ValueError):
                            r.stage(scope, label, bad, n)

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            json.loads('{"order":"PSO","order":"POS"}', object_pairs_hook=r.feed.unique)


if __name__ == "__main__":
    unittest.main()
