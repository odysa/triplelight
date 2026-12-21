"""Keep the seed-elision charge distinct from root discovery and direct credit."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .role_reuse import execute
from .role_seed import PACKET, compile_profiler, decode, fixtures, verify
from .role_support_family import write


class Charges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.path = Path(tmp.name) / "rows"
        cls.bin = Path(tmp.name) / "seed"
        compile_profiler(cls.bin)

    def forecast(self, rows, s, t):
        write(sorted(rows), self.path)
        q = dict(predicate=0, left=[[s, 2], [s, 3], [9, 0]], right=[[t, 7]])
        return decode(execute(self.bin, self.path, "role", q))

    def test_registered(self):
        receipt = json.loads(PACKET.read_bytes())
        result = verify(receipt)
        self.assertEqual((result["panels"]["cases"], result["stress"]["cases"]), (156, 48))
        for label, arm, path, q in fixtures():
            self.assertEqual(execute(self.bin, path, arm, q), receipt["stress"][label])

    def test_sibling_return(self):
        for s, t in ((0, 1), (1, 0)):
            jobs = self.forecast([(s, 0, t), (1, 0, 1)], s, t)
            for mode, (head, table) in jobs.items():
                self.assertEqual(head["mass"], 35)
                self.assertEqual(head["aliases"], int(mode != "Raw"))
                if mode != "Raw":
                    self.assertEqual(table["minseed"]["peak"] - table["minlate"]["peak"], 1)

    def test_live_return(self):
        jobs = self.forecast([(0, 0, 0)], 0, 0)
        for head, table in jobs.values():
            self.assertEqual((head["mass"], head["returns"], head["aliases"]), (35, 2, 0))
            self.assertEqual(table["minseed"], table["minlate"])

    def test_empty_seeds(self):
        jobs = self.forecast([(0, 0, 1)], 1, 0)
        for mode, (head, table) in jobs.items():
            self.assertEqual((head["mass"], head["returns"], head["aliases"]), (0, 0, 0))
            self.assertEqual(table["minseed"]["peak"] - table["minlate"]["peak"],
                             2 if mode == "Raw" else 0)


if __name__ == "__main__":
    unittest.main()
