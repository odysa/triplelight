"""Finite-model checks and negative controls on the archived data. No JVM required."""

from copy import deepcopy
from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixtures
import receipts
import reference as r


def encode(values):
    def term(value):
        if value.startswith("_:"):
            return {"type": "bnode", "value": value[2:]}
        return {"type": "uri", "value": value[1:-1]}

    return r.wire({"head": {"vars": ["x"]}, "results": {"bindings": [{"x": term(v)} for v in values]}})


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = r._book()
        cls.saved = receipts.records()

    def test_positive_lengths(self):
        edges = list(product(range(3), repeat=2))
        for mask in range(1 << len(edges)):
            model = fixtures.Closure()
            adj = [set() for _ in range(3)]
            for i, (x, y) in enumerate(edges):
                if mask & (1 << i):
                    model.add(x, y)
                    adj[x].add(y)
            expected = []
            for x in range(3):
                frontier = {x}
                for _ in range(3):
                    frontier = {z for y in frontier for z in adj[y]}
                    if x in frontier:
                        expected.append(x)
                        break
            self.assertEqual(model.returns(), expected)
        with self.assertRaises(ValueError):
            fixtures.Monotone().add(b"b", b"a")

    def test_typed_rows(self):
        raw = self.saved["ordinary01"]["payload"]["bodies/base.srj"].encode()
        self.assertTrue(r.compare("ordinary", "base", raw, id_rows=5)["semantic"])
        self.assertFalse(r.compare("ordinary", "base", raw)["registered"])
        self.assertFalse(r.compare("ordinary", "ordered", raw)["semantic"])
        with self.assertRaises(ValueError):
            r.compare("ordinary", "base", raw, id_rows=4)
        for bad in (raw.replace(b'"x":', b'"x": null, "x":', 1),
                    raw.replace(b'"uri"', b'"literal"', 1),
                    raw.replace(b'"uri"', b'"uri", "datatype":"urn:no"', 1),
                    raw.replace(b'"bindings"', b'"bindings": [],"extra"', 1), raw[:-5]):
            with self.assertRaises(ValueError):
                r.compare("ordinary", "base", bad)

    def test_blank_multiplicity_and_duplicate_iris(self):
        info = self.entries["ordinary"]["blank_join"]
        values = [v.replace("_:b", "_:other") for v in info["expected"]]
        score = r.compare("ordinary", "blank_join", encode(values[::-1]))
        self.assertEqual(score["blank"], [1, 1, 2])
        self.assertTrue(score["same_jena_bag"] and score["registered"])
        values[-1] = values[1]
        self.assertFalse(r.compare("ordinary", "blank_join", encode(values))["semantic"])
        values = self.entries["ordinary"]["prebound"]["expected"]
        self.assertFalse(r.compare("ordinary", "prebound", encode(sorted(set(values))))["semantic"])

    def test_unordered_slices(self):
        for name in ("slice", "slice_swapped"):
            info = self.entries["ordinary"][name]
            legal = registered = 0
            for a, b in product(info["domain"], repeat=2):
                score = r.compare("ordinary", name, encode([a, b]))
                legal += score["semantic"]
                registered += score["registered"]
            self.assertEqual((legal, registered), (20, 1))
            self.assertFalse(r.compare("ordinary", name, encode(info["domain"]))["semantic"])

    def test_namespace_and_order(self):
        raw = self.saved["fan02"]["payload"]["bodies/fan0032.srj"].encode()
        result = r.compare("fan", "fan0032", raw, mapped=True)
        self.assertTrue(result["registered"] and result["semantic"] and result["same_jena_order"])
        self.assertEqual(result["evidence"], "direct")
        with self.assertRaises(ValueError):
            r.compare("fan", "fan0032", raw)
        inverse = encode(self.entries["fan"]["fan0032"]["expected"])
        self.assertEqual(r.compare("fan", "fan0032", inverse)["evidence"], "translated")
        with self.assertRaises(ValueError):
            r.compare("fan", "fan0032", inverse, mapped=True)
        reversed_body = encode(self.entries["fan"]["fan0032"]["expected"][::-1])
        self.assertFalse(r.compare("fan", "fan0032", reversed_body)["semantic"])

    def test_timeout_is_not_an_empty_reference(self):
        partial = self.saved["stress01"]["payload"]["bodies/cap65536.srj"].encode()
        with self.assertRaises(ValueError):
            r.compare("stress", "cap65536", partial)
        entry = self.entries["stress"]["cap65536"]
        score = r.compare("stress", "cap65536", encode(entry["expected"]))
        self.assertTrue(score["semantic"])
        self.assertEqual(score["evidence"], "model_only")
        self.assertIsNone(score["same_jena_bag"])
        self.assertFalse(r.compare("stress", "cap65536", encode([]))["registered"])

    def test_ledger_drift(self):
        packet = self.saved["stress01"]
        plan = r.parse(packet["context"].encode())["inputs"]
        entries = deepcopy(self.entries["stress"])
        for original, replacement in (
            (plan["graph"], "other"), (plan["queries"]["wide64"], "other"),
            ("timeout", "ok"), ("end\t3", "end\t0"), ("5.4.0", "5.3.0"),
        ):
            altered = packet["payload"].copy()
            altered["ledger.tsv"] = altered["ledger.tsv"].replace(original, replacement, 1)
            with self.assertRaises(ValueError):
                receipts.ledger("stress01", plan, altered, entries)
        altered = packet["payload"].copy()
        altered["bodies/cap65536.srj"] += " "
        with self.assertRaises(ValueError):
            receipts.ledger("stress01", plan, altered, entries)
        for key in ("fan01", "nested01"):
            payload = self.saved[key]["payload"].copy()
            payload["java.stderr"] = ""
            plan = r.parse(self.saved[key]["context"].encode())["inputs"]
            with self.assertRaises(ValueError):
                receipts.ledger(key, plan, payload, self.entries[plan["profile"]])

    def test_summary(self):
        summary = r.parse((r.HERE / "summary.json").read_bytes())
        outcomes = [entry for run in summary["jena"].values() for entry in run.values()]
        groups = [x for study in summary["native"].values() for profile in study.values()
                  for x in profile.values()]
        self.assertEqual([sum(o["status"] == k for o in outcomes)
                          for k in ("blocked", "timeout", "ok")], [50, 3, 79])
        self.assertEqual(sum(x.get("rows", 0) for x in outcomes), 16_498)
        self.assertEqual([sum(x.get(k, 0) for x in groups) for k in (
            "assigned", "verified", "direct", "translated", "model_only", "memory_limit",
            "different_slice_bag", "other_legal_order")], [8176, 8126, 4908, 3184, 34, 50, 48, 3888])


if __name__ == "__main__":
    unittest.main()
