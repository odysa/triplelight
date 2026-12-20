"""Render invented campaign receipts and verify that disagreement is never hidden."""
from contextlib import redirect_stderr
from io import StringIO
import unittest

import audit
import audit_pack as evidence
from prepare import digest
import report
from test_audit import Campaign, write


class Reports(Campaign):
    def setUp(self):
        super().setUp()
        write(self.root, {"labels": self.labels})
        audit.main(["scope", str(self.root), str(self.root/"labels"), str(self.root/"scope")])
        self.md = self.root / "table.md"
        self.args = [str(self.md), "--scope", str(self.root/"scope")]
        for name in ("original", "derived"):
            write(self.java, self.receipts(jena=True, suite="full", mapped=name == "derived"))
            write(self.root, {name: evidence.pack(self.java)})
            self.args.extend(["--" + name, str(self.root / name)])
        write(self.tl, self.receipts(suite="full"))
        self.current = evidence.pack(self.tl)
        write(self.root, {"both": self.current})
        self.args.extend(["--candidate", "next", str(self.root / "both")])

    def test_pairs_subsets_caps_and_dispositions(self):
        self.current["inputs_sha256"]["samples.jsonl"] = digest(b"another campaign")
        self.current["modes"].pop("http")
        self.current["modes"]["ids"]["outcomes"][self.ids[5]] = "oversized_rows"
        self.current["budgets"]["memory_mib"] *= 2
        write(self.root, {"later": self.current})
        args = [*self.args, "--baseline", "next", "--candidate", "later", str(self.root/"later")]
        self.assertEqual(report.main(args), 0)
        md = self.md.read_text()
        self.assertIn("| Materialized ID results, minimum | — | — | — | 5 | 6 |", md)
        self.assertIn("| Other ID attempts | — | — | — | 2 | 1 |", md)
        self.assertIn("| next IDs | `memory_limit` | later IDs | 1 | 0 | 1 |", md)
        self.assertIn("Budget difference", md)
        self.assertIn("| next HTTP | next IDs | 4 | 0 | 0 | 0 | 3 |", md)
        self.assertIn("| Jena mapped | next HTTP | 3 | 0 | 1 | 1 | 2 |", md)
        self.assertIn("| Jena mapped | next IDs | 3 | 0 | 1 | 1 | 2 |", md)
        self.assertIn("| Jena original | Jena mapped | 4 | 0 |", md)
        self.assertIn("covered (3) | unknown (4)", md)
        self.assertNotIn("MISMATCH", md)
        self.assertNotIn(str(self.root), md)

    def test_two_packs_for_one_release_and_mismatch_across_three_kinds_of_pair(self):
        for mode in ("http", "ids"):
            pack = dict(self.current, modes={mode: self.current["modes"][mode]})
            if mode == "ids":
                pack["modes"][mode]["outcomes"][self.ids[0]] = [1, digest(b"changed")]
            write(self.root, {mode: pack})
        args = self.args[:-3]
        for mode in ("http", "ids"):
            args.extend(["--candidate", "next", str(self.root / mode)])
        err = StringIO()
        with redirect_stderr(err):
            self.assertEqual(report.main(args), 1)
        md = self.md.read_text()
        for text in (err.getvalue(), md):
            self.assertIn("MISMATCH", text)
            self.assertIn("3 answer comparisons", text)
        self.assertIn(f"| Jena mapped | next IDs | same | {self.ids[0]} | unknown |", md)
        self.assertIn(f"| next HTTP | next IDs | same | {self.ids[0]} | unknown |", md)
        self.assertIn(f"| Jena original | next IDs | cross | {self.ids[0]} | unknown |", md)

    def test_mixed_suites_duplicates_and_wrong_labels_fail_closed(self):
        write(self.tl, self.receipts())
        write(self.root, {"gate": evidence.pack(self.tl)})
        for extra in (["--candidate", "gate", str(self.root/"gate")],
                      ["--candidate", "other", str(self.root/"both")],
                      ["--candidate", "name | private", str(self.root/"both")],
                      ["--baseline", "missing"],
                      ["--original", str(self.root/"derived")]):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                report.main(self.args + extra)
            self.assertFalse(self.md.exists())

    def test_invalid_typed_receipt_cannot_enter_table(self):
        self.current["modes"]["ids"]["outcomes"][self.ids[0]] = [1, "bad"]
        write(self.root, {"both": self.current})
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            report.main(self.args)
        self.assertFalse(self.md.exists())


if __name__ == "__main__":
    unittest.main()
