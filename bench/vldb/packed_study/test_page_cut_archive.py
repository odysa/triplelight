"""Check every retained simultaneous-price witness and article comparison."""
from collections import Counter
import gzip
import json
import unittest

from check_page_transfer import RESULTS
from page_cut_check import MODES, decode
from page_cut_run import aggregate, samples

OUTPUT = RESULTS/"vldb-pos-page-cut-v1"


class Article(unittest.TestCase):
    def test_witnesses(self):
        certificate = json.loads((OUTPUT/"certificate.json").read_bytes())
        controls = certificate["controls"]
        self.assertEqual(aggregate(controls), certificate["summary"])
        seen = set()
        comparisons = Counter()
        for spec, trace, _ in samples():
            label = spec["name"]
            seen.add(label)
            record = json.loads(gzip.decompress((OUTPUT/(label+".json.gz")).read_bytes()))
            self.assertEqual(record["spec"], spec)
            self.assertEqual(record["run"]["status"], 0)
            row = controls[label]
            self.assertEqual(row["labels"], spec["labels"])
            points = decode(record["run"]["raw"], trace, spec["staged"],
                            spec["prior"], spec["feasible"])
            for m in MODES:
                self.assertEqual(points[m]["lower"], row[m])
            staged = spec["staged"]
            self.assertEqual(points["coupled"]["value"], spec["prior"]["value"])
            self.assertEqual(row["joint"], row["pages"])
            comparisons[staged, "joint_lost"] += points["joint"]["value"] < points["pages"]["value"]
            comparisons[staged, "pages_lost"] += points["pages"]["value"] < points["fractional"]["value"]
            self.assertEqual(row["pages"]-row["fractional"], int(spec["graph"] == "synthetic-v5"))
        self.assertEqual(seen, set(controls))
        for rule, expected in enumerate((8, 9)):
            self.assertEqual(comparisons[rule, "joint_lost"], expected)
            self.assertEqual(comparisons[rule, "pages_lost"], 8)
        for row in certificate["summary"].values():
            self.assertEqual(tuple(row[k] for k in (*MODES, "feasible", "closed")),
                             (679, 707, 713, 713, 774, 11))
