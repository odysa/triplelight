"""Exercise the public reader against in-memory changes. No engines or private inputs."""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check


class Coverage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = (HERE / "coverage.tsv").read_bytes()
        cls.doc = (HERE / "README.md").read_text(encoding="utf8")

    def rejects(self, data, doc=None):
        with self.assertRaises(ValueError):
            check.verify(data, self.doc if doc is None else doc)

    def test_public_projection(self):
        check.verify(self.data, self.doc)
        rows = check.check(self.data)
        self.assertEqual([r[0] for r in rows[1:] if r[3] == "match"], [126, 124, 127, 123])
        self.assertEqual(sum(r[2] for r in rows[1:] if r[3] == "match"), 21243)
        self.assertEqual(sum(r[2] for r in rows[1:] if r[4] == "match"), 732066)

    def test_control_separate(self):
        self.rejects(self.data.replace(b"control", b"target", 1))
        self.rejects(self.data.replace(b"pass", b"match", 1))

    def test_timeout_retained(self):
        self.rejects(self.data.replace(b"incomplete/timeout", b"match", 1))
        self.rejects(self.data.replace(b"incomplete/timeout", b"disagreement", 1))

    def test_projection_disagreement(self):
        self.rejects(self.data.replace(b"incomplete/timeout\tmatch", b"incomplete/timeout\tdisagreement", 1))

    def test_empty_and_oversize(self):
        self.rejects(self.data.replace(b"target\t0\tmatch", b"target\t0\tincomplete/timeout"))
        self.rejects(self.data.replace(b"709993", b"100000"))

    def test_shape_and_order(self):
        lines = self.data.splitlines(keepends=True)
        self.rejects(b"".join(lines[:-1]))
        self.rejects(b"".join(lines[:-1] + [lines[-2]]))
        self.rejects(b"".join(lines[:2] + [lines[3], lines[2]] + lines[4:]))
        self.rejects(self.data.replace(b"role", b"extra\trole", 1))
        self.rejects(self.data[:-1])

    def test_projection_limits(self):
        self.rejects(self.data.replace(b"6117651", b"6117650"))
        self.rejects(self.data.replace(b"8644940", b"24000001"))
        self.rejects(self.data.replace(b"5121874", b"-1"))
        self.rejects(self.data.replace(b"13047979", b"13047980", 1))

    def test_stale_table(self):
        self.rejects(self.data, self.doc.replace("Full mapped HDT", "Other graph"))
        self.rejects(self.data.replace(b"5121874", b"5121873"))
        self.rejects(self.data, self.doc + self.doc)


if __name__ == "__main__":
    unittest.main()
