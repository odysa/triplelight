"""Positive and adversarial checks over the public evidence, without running any engine."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r
import prepare as p


class Evidence(unittest.TestCase):
    def setUp(self):
        self.data = r.load(r.HERE / "data")

    def test_replay(self):
        r.validate_seal()
        tables = r.summarize(self.data)
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "fresh"
            r.write(out, tables)
            self.assertEqual(
                {f.name: f.read_bytes() for f in out.iterdir()},
                {f.name: f.read_bytes() for f in (r.HERE / "expected").glob("*.csv")},
            )

    def test_gate_ledgers(self):
        results = r.summarize(self.data)
        primary, compared, later = results["volume"]
        self.assertEqual(primary["streams"] + compared["streams"], 34)
        self.assertEqual(primary["candidate_bytes"] + compared["candidate_bytes"], 81_600_000_000)
        self.assertEqual(later["candidate_bytes"], 4_800_000_000)
        self.assertEqual(sum(row["candidate_bytes"] for row in results["volume"]), 86_400_000_000)
        self.assertEqual(
            [row["trial"] for row in results["exports"] if row["gate"] != "ok"], ["SOP-1", "OPS-1"]
        )
        self.assertEqual(sum(row["children"] for row in results["coverage"]), 60)

    def test_accounting(self):
        results = r.summarize(self.data)
        storage = {row["arm"]: row for row in results["storage"]}
        self.assertEqual(storage["A"]["index_bytes"], 2_075_878_972)
        self.assertEqual(storage["B"]["index_bytes"], 3_187_698_986)
        self.assertEqual(storage[r.STAR]["index_bytes"], 706_883_848)
        self.assertEqual(len(results["construction"]), 16)
        metrics = {row["trial"]: row for row in results["exports"]}
        self.assertEqual(metrics["SPO-2"]["wall_ratio_A"], "3.273734")
        self.assertEqual(metrics["SPO-2"]["scan_ratio_A"], "4.630050")

    def test_false_claims(self):
        # Exercise semantic checks separately from content digests.
        mutations = [
            ("runs", "1-1", "resident", "1"),
            ("runs", "PSO-ref", "extra_pages", "0"),
            ("runs", "1-2", "wall_ns", "100"),
            ("runs", "SOP-1", "stderr_bytes", "0"),
            ("runs", "SPO-2", "process", "timeout"),
            ("runs", "1-3", "max_rss_bytes", "0"),
            ("runs", "OPS-check", "exit_code", "1"),
            ("indexes", "A", "bytes", "2075878972"),
            ("indexes", "B", "headers", "336"),
            ("indexes", r.STAR, "incidence", "1"),
            ("builds", "pair-2", "same_bytes_checked", "0"),
            ("builds", "2-1", "image_sha256", "0" * 64),
            ("builds", "1-2", "persist_ns", "1"),
            ("streams", "OPS-1", "gate", "ok"),
            ("streams", "SOP-1", "original_witness", "SOP-6"),
            ("streams", "SOP-1", "warning", ""),
            ("streams", "OPS-1", "posthoc_witness", "SOP-check"),
            ("streams", "PSO-2", "original_witness", "SPO-2"),
            ("streams", "SPO-1", "rows", "99999999"),
            ("streams", "POS-1", "output_bytes", "2400000001"),
            ("streams", "OPS-2", "output_sha256", "1" * 64),
            ("references", "SOP-check", "stream", "SOP-2"),
            ("references", "OPS-check", "source_sha256", "a" * 64),
            ("references", "OPS-check", "first", "1,2,3"),
            ("references", "OSP-ref", "match", "error"),
            ("pins", "capture", "sha256", "c" * 64),
        ]
        for name, row_id, key, value in mutations:
            with self.subTest(table=name, id=row_id, field=key):
                row = next(t for t in self.data[name] if next(iter(t.values())) == row_id)
                with patch.dict(row, {key: value}), self.assertRaises(ValueError):
                    r.summarize(self.data)

    def test_incomplete(self):
        for name in ("references", "streams", "builds", "runs", "indexes"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    r.summarize(self.data | {name: self.data[name][:-1]})

    def test_redaction_and_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            with self.assertRaisesRegex(ValueError, "nonportable"):
                r.write(folder / "new", {"fixture": [dict(value="include/host")]})
            entry = folder / "entry"
            entry.write_bytes(b"one")
            m = folder / "manifest"
            m.write_text(r.digest(entry) + "  entry\n")
            self.assertEqual(p.manifest(m), {"entry": r.digest(entry)})
            entry.write_bytes(b"two")
            with self.assertRaisesRegex(ValueError, "inventory hash"):
                p.manifest(m)
            m.write_text(r.digest(entry) + "  ../entry\n")
            with self.assertRaisesRegex(ValueError, "inventory path"):
                p.manifest(m)


if __name__ == "__main__":
    unittest.main()
