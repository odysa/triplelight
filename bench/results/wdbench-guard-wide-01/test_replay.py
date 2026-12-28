"""Offline consistency and publication commitment checks."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay

HERE = Path(__file__).resolve().parent


class Margins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = (HERE / "outcomes.tsv").read_bytes()

    def edited(self, i, j, value):
        rows = self.raw.split(b"\n")
        fields = rows[i].split(b"\t")
        fields[j] = value
        rows[i] = b"\t".join(fields)
        return b"\n".join(rows)

    def test_frozen(self):
        table = replay.replay(self.raw)
        self.assertEqual(len(table.splitlines()), 4)
        self.assertEqual((HERE / "README.md").read_text(encoding="utf-8").count(table), 1)
        rows = replay.margins(self.raw)
        for api in ("ids", "http"):
            self.assertEqual(rows[api, "N"], (2, 0, 2))
            self.assertEqual(rows[api, "V"], (2, 2, 0))

    def test_each_count(self):
        for i in range(1, 5):
            for j in range(2, 8):
                with self.subTest(row=i, field=j):
                    self.assertRaises(ValueError, replay.margins, self.edited(i, j, b"1"))

    def test_labels_and_shape(self):
        for bad in (self.raw[:-1], self.raw + b"\n", self.edited(1, 1, b"V"),
                    self.edited(2, 0, b"http"), self.edited(3, 2, b"02"),
                    self.edited(4, 2, b"2\textra")):
            self.assertRaises(ValueError, replay.margins, bad)

    def test_valid_alternative_is_not_the_publication(self):
        changed = self.raw.replace(b"ids\tN\t2\t0\t2\t2\t0\t0", b"ids\tN\t2\t1\t1\t1\t1\t1")
        self.assertEqual(replay.margins(changed)["ids", "N"], (2, 1, 1))
        self.assertRaises(ValueError, replay.replay, changed)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Margins)
    result = unittest.TestResult()
    suite.run(result)
    if not result.wasSuccessful() or result.testsRun != 4:
        sys.exit("Aggregate checks failed.")
    print("PASS four public checks")
