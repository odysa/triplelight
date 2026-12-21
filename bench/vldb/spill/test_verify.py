"""Missing, repeated and mislabeled calls must not disappear into totals."""
import unittest

from . import verify


class SpillReceipts(unittest.TestCase):
    def test_both_sides_and_the_failure_are_pinned(self):
        result = verify.report()
        self.assertEqual(result["direct"]["legacy"], result["tagged"]["legacy"])
        self.assertEqual(result["tagged"]["tagged"]["limit"], 2)
        self.assertEqual(result["direct"]["direct"], {"limit": 1, "ok": 7, "storage": 1})

    def test_drop_duplicate_relabel_and_charge_mutations_are_rejected(self):
        text = (verify.DIRECTORY / "direct.tsv").read_text()
        lines = text.splitlines()
        for changed in ("\n".join(lines[0:1]+lines[2:]),
                        text+lines[2]+"\n",
                        text.replace("storage", "ok"),
                        text.replace("122763", "122762"),
                        text.replace("98400\t98400", "98400\t0"),
                        text.replace("left\ttrue\ttrue", "left\ttrue\tfalse")):
            with self.assertRaises(ValueError):
                verify.check(changed, "direct")
