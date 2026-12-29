"""Small offline mutation checks for the ordered response and input contracts."""

import json
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixtures
import generate
import grade
import truth
import verify


class AnswerChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = generate.payload("small")
        cls.graph = truth.Graph(data["graph.nt"])
        cls.requests = dict(line.split("\t") for line in data["requests.tsv"].decode().splitlines())
        cls.expected = {row["name"]: row for row in verify.table(data["expected.tsv"])}

    def rows(self, name):
        return truth.answer(self.graph, truth.parse(self.requests[name]))[0]

    def test_same_bag_wrong_order(self):
        reference = self.rows("front1g")
        resolved = self.rows("front1r")
        self.assertEqual(reference, self.rows("front1b"))
        self.assertEqual(Counter(reference), Counter(resolved))
        self.assertNotEqual(reference, resolved)
        with self.assertRaises(ValueError):
            grade.compare(b"".join(truth.encoded(resolved)), self.expected["front1g"])

    def test_preserved_marginals_and_wrong_multiplicity(self):
        rows = self.rows("burst1g")
        alternate = self.rows("burst0g")
        self.assertEqual(len(rows), len(alternate))
        self.assertEqual(Counter(r[0] for r in rows), Counter(r[0] for r in alternate))
        self.assertNotEqual(Counter(rows), Counter(alternate))
        for wrong in (alternate, rows[:-1], rows + rows[:1], list(dict.fromkeys(rows))):
            with self.assertRaises(ValueError):
                grade.compare(b"".join(truth.encoded(wrong)), self.expected["burst1g"])

    def test_exact_terms(self):
        rows = self.rows("late1g")
        raw = b"".join(truth.encoded(rows))
        expected = self.expected["late1g"]
        pretty = json.dumps(json.loads(raw), sort_keys=True, indent=2).encode()
        self.assertEqual(grade.compare(pretty, expected), expected["sha256"])
        for change in (
            lambda obj: obj["head"]["vars"].reverse(),
            lambda obj: obj["results"]["bindings"][0].pop("suffix"),
            lambda obj: obj["results"]["bindings"][0].update(x={"type": "uri", "value": "urn:x"}),
            lambda obj: obj["results"]["bindings"][0]["y"].update(type="literal"),
            lambda obj: obj["results"]["bindings"][0]["name"].update(value="urn:wrong"),
        ):
            doc = json.loads(raw)
            change(doc)
            with self.assertRaises(ValueError):
                grade.compare(truth.compact(doc), expected)
        with self.assertRaises(ValueError):
            grade.compare(raw.replace(b'"head":', b'"head":{},"head":', 1), expected)

    def test_arq_receipt(self):
        root = fixtures.ROOT / "small"
        summary = json.loads((root / "manifest.json").read_bytes())
        status = (root / "jena.tsv").read_text(encoding="ascii")
        verify.receipts(root, summary, status)
        with self.assertRaises(ValueError):
            verify.receipts(root, summary, status.replace("ok", "error", 1))
        with self.assertRaises(ValueError):
            verify.receipts(root, dict(summary, graph_sha256="0" * 64), status)

    def test_cargo_controls(self):
        q = truth.parse(self.requests["cargo1g"])
        rows, candidates = truth.answer(self.graph, q)
        self.assertEqual((candidates, len(rows), len(set(rows))), (19328, 1692, 904))
        self.assertEqual(Counter(rows), Counter(self.rows("cargo1r")))
        with self.assertRaises(ValueError):
            fixtures.project_lock(fixtures.ROOT / "cargo.tsv")


if __name__ == "__main__":
    unittest.main()
