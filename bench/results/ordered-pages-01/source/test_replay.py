"""In-memory negative controls for the archived source study. No program or network launches."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks
import revision as r
import verify as v


class Revision(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = r.read_base()
        cls.raw = r.unpack(r.MEASURED)

    def test_preimage_and_source(self):
        r.check_base(self.base)
        for path in (r.MASK, "Cargo.lock", "bench/vldb/passes.rs"):
            changed = self.base["hashes"] | {path: "0" * 64}
            with self.assertRaises(AssertionError):
                r.reconstruct(self.base | {"hashes": changed})
        inventory = self.base["entries"].copy()
        inventory.pop("Cargo.lock")
        with self.assertRaises(AssertionError):
            r.check_base(self.base | {"entries": inventory})

    def test_hunk(self):
        lines = [b"@@ -1,2 +1,2 @@\n", b" a\n", b"-b\n", b"+X\n"]
        self.assertEqual(r.apply_hunks(b"a\nb\nc\n", lines), b"a\nX\nc\n")
        for bad in (lines[:-1], [lines[0], b" z\n", *lines[2:]], lines + lines,
                    [b"@@ -1,2 +2,2 @@\n", *lines[1:]]):
            with self.assertRaises(AssertionError):
                r.apply_hunks(b"a\nb\nc\n", bad)

    def test_new_file(self):
        for old, new in ((b"--- /dev/null", b"--- a/file"),
                         (b"mode 100644", b"mode 100755"),
                         (b"000000000..", b"100000000.."),
                         (b"@@ -0,0 +1,461 @@", b"@@ -0,0 +2,461 @@"),
                         (b"fn rank_page(", b"fn other(")):
            self.assertIn(old, self.raw)
            with self.assertRaises(AssertionError):
                r.overlay(self.base, self.raw.replace(old, new, 1))

    def test_revisions(self):
        first, second, measured = (r.overlay(self.base, r.unpack(k))[0] for k in r.PATCHES)
        r.history(first, second, measured)
        for bad in ((first, first, measured), (first, second, second), (first, measured, second)):
            with self.assertRaises(AssertionError):
                r.history(*bad)


class Evidence(unittest.TestCase):
    def test_hidden_failures(self):
        rec = json.loads((v.HISTORY / "receipt.json").read_bytes())
        for index in ("1", "2"):
            rows = checks.rows("checks.tsv")
            for row in rows:
                if row[0] == index:
                    row[3] = "0"
            with self.assertRaises(AssertionError):
                checks.checks(rows, rec)
        w3c = checks.rows("w3c.tsv")
        next(r for r in w3c if r[1] == "cast-decimal")[-1] = "pass"
        with self.assertRaises(AssertionError):
            checks.conformance(w3c)
        rust = checks.rows("rust.tsv")
        next(r for r in rust if r[-1] == "ignored")[-1] = "ok"
        with self.assertRaises(AssertionError):
            checks.rust(rust)

    def test_recording_contract(self):
        rec = json.loads((v.HISTORY / "receipt.json").read_bytes())
        fields = {"study", "source", "kit", "binary", "pins"}
        mock = {k: rec[k] for k in fields}
        mock.update(
            build_log_sha256=rec["plan"]["build.log"], source_archive_sha256=rec["plan"]["source.zip"],
            data_pin=v.panel.DATA_PIN, input_pin=v.panel.INPUT_PIN, registered_order_sha256=v.ORDERS,
            registered_slots=dict(diagnostic=6, timed=72), gate_calls=432, common_boot=True,
            stage_errors={s: [] for s in rec["pins"]},
            stage_exits={s: 0 for s in set(rec["pins"]) | {"check"}},
        )
        v.compare(mock, rec)
        for k in mock:
            with self.assertRaises(AssertionError):
                v.compare(mock | {k: None}, rec)


if __name__ == "__main__":
    unittest.main()
