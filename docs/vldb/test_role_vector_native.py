"""Challenge the predeclared prices and both successful and refused raw trials."""

import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from . import role_vector_alias as tiny
from . import role_vector_native as native


class PhysicalVector(unittest.TestCase):
    def test_nontrivial_shift(self):
        grid = native.VectorCampaign()
        _, options = grid.prices("panels", "role-skew")["Marks"]
        cost = options["minall"]
        counters = dict(cost["traffic"], transient=cost["transient_ideal"],
                        transient_discovery=cost["transient_discovery"],
                        discovery_bytes=cost["discovery_bytes"],
                        discovery_capacity=cost["discovery_capacity"])
        row = dict(tables={"peak_capacity_bytes": cost["capacity_ideal"]}, vector=counters)
        native.vector(row, cost, options["minlate"])
        for name in counters:
            value = counters[name] + 1 if name != "transient" else cost["transient_high"] + 1
            forged = dict(row, vector=dict(counters, **{name: value}))
            with self.subTest(key=name), self.assertRaises(ValueError):
                native.vector(forged, cost, options["minlate"])

    def test_tiny(self):
        result = tiny.verify(tiny.RECEIPTS)
        self.assertEqual(sum(v["aliases"] for v in result.values()), 60)
        self.assertEqual(sum(v["exact"] for v in result.values()), 288)
        self.assertEqual(result["dead"]["before_reverse"], 72)

    def test_tampered_prefix(self):
        with gzip.open(tiny.RECEIPTS) as io:
            rows = list(map(json.loads, io))
        with TemporaryDirectory() as work:
            path = Path(work) / "new.json.gz"
            for index in (3, 4):
                self.assertIn("request", rows[index])
                old = rows[index]["result"]["stdout"]
                bad = json.loads(old)
                bad["vector"]["grows"] += 1
                rows[index]["result"]["stdout"] = json.dumps(bad)
                with gzip.open(path, "wt") as out:
                    for row in rows:
                        print(json.dumps(row), file=out)
                with self.subTest(index=index), self.assertRaises(ValueError):
                    tiny.verify(path)
                rows[index]["result"]["stdout"] = old


if __name__ == "__main__":
    unittest.main()
