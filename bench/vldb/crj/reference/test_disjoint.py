"""Validate the historical empty-bag witness and reject incomplete evidence."""
import json
import unittest

from disjoint import HERE, JAVA, KEY, NAMES, REQUEST, WD, digest, mapping, parse
from prepare import FILES, REVISION


class Disjoint(unittest.TestCase):
    def setUp(self):
        record = HERE.parents[2] / "results/crj-reference/disjoint-171.json"
        self.data = json.loads(record.read_bytes())
        self.lines = self.data["observations"]

    def test_physical_identity(self):
        d = self.data
        self.assertEqual(d["source_commit"], REVISION)
        self.assertEqual(d["source_sha256"], {k: sha for k, (_, sha) in FILES.items()})
        self.assertEqual(d["query_sha256"], {KEY: REQUEST})
        mapping(WD / "variant.json", dict(d))
        self.assertEqual(d["mapping_sha256"], digest((WD / "variant.json").read_bytes()))
        self.assertEqual(d["graph_variant"], "derived-55-v1")
        self.assertEqual(d["index_sha256"], "7379f2c2fc052512364c0bc48e45b1dbf40dd438cec478e4dcc84b10608c24ce")
        self.assertEqual(d["sources"], {p.name: digest(p.read_bytes()) for p in JAVA})

    def test_witness(self):
        self.assertEqual(self.data["witness"], parse(self.lines))
        self.assertEqual(parse(self.lines)["object"], dict(rows=1417500, shared_terms=0))
        self.assertEqual(parse(self.lines)["subject"], dict(rows=680971, shared_terms=380567))
        self.assertEqual(self.data["answers"], {KEY: [0, digest(json.dumps(sorted(NAMES)).encode())]})

    def test_corrupt_reports(self):
        for i, bad in enumerate(("role=subject rows=1 shared_terms=2", "role=object rows=2 shared_terms=1",
                                 "joint_terms=1", "jena reversed=true timeout", "jena reversed=true empty")):
            with self.subTest(i=i), self.assertRaises(ValueError):
                parse(self.lines[:i] + [bad] + self.lines[i+1:])
        with self.assertRaises(ValueError):
            parse(self.lines[:-1])


if __name__ == "__main__":
    unittest.main()
