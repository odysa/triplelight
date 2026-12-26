"""Small offline controls. No archival inputs, worker or query files."""
import gzip
from pathlib import Path
import tempfile
import unittest

import w4_compare as analysis
import w4_stage as stage


def ok(n, sha, label="match", blanks=0):
    return dict(status="ok", typed=[n, sha * 64], reference=label, blank_nodes=blanks)


class Controls(unittest.TestCase):
    def test_historical_commitment_cannot_register_or_pack_new_data(self):
        runner = stage.runner
        policy = stage.registration("full")["requested"]["P"]
        self.assertNotEqual(runner.collector(), stage.COLLECTOR)
        with self.assertRaisesRegex(ValueError, "collector source mismatch"):
            runner.registration("ids", "full", policy, stage.COLLECTOR)
        with self.assertRaisesRegex(ValueError, "collector source mismatch"):
            stage.pack.collect(None, None, stage.COLLECTOR)
        with self.assertRaisesRegex(ValueError, "unknown collector"):
            stage.pack.settings({"binaries": {"ids": ""}, "suite": "full"}, "1" * 64)

    def test_stream_carries_no_extra_member_or_header(self):
        raw = gzip.compress(b"{}", mtime=0)
        self.assertEqual(stage.payload(raw), b"{}")
        for changed in [raw + raw, raw + b"\0", raw[:-2], raw[:3] + b"\x08" + raw[4:10] + b"file\0" + raw[10:]]:
            with self.subTest(size=len(changed)), self.assertRaises(ValueError):
                stage.payload(changed)

    def test_register_original_raw_slots_only(self):
        item = {key + "_sha256": "a" * 64 for key in ("samples", "cgroups", "coverage", "receipt")}
        item["residency"] = dict(before={}, after={}, exit_code=0)
        files = stage.commitments("P-ids", "b" * 64, item)["files"]
        self.assertEqual(len(files), 7)
        self.assertEqual(files["P-ids.status"], stage.digest(b"0\n"))
        self.assertNotIn("P-ids.log", files)
        self.assertEqual(stage.registration("gate")["requested"]["X"]["disjoint"], "1")
        self.assertIsNone(stage.registration("full")["requested"]["P"]["disjoint"])

    def test_reject_tampered_public_root_before_replay(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "roster.json").write_bytes(b"{}\n")
            with self.assertRaises(ValueError):
                stage.check(root, "full", "a" * 64)
            with self.assertRaises(ValueError):
                stage.locked(root, "gate", {}, stage.digest(stage.canonical({})))

    def test_schedule_denominators(self):
        gate = analysis.schedule("gate")
        full = analysis.schedule("full")
        self.assertEqual(gate, [k for k in full if k in set(gate)])
        self.assertEqual(len(set(gate)), 30)
        self.assertEqual(len(set(full)), 2658)
        self.assertNotEqual(analysis.denominator(gate), analysis.denominator(reversed(gate)))

    def test_signed_primary_loss_and_ungraded_conflict(self):
        keys = ["paths/1", "paths/2", "paths/3", "paths/4"]
        first = dict(zip(keys, [ok(1, "a"), ok(2, "b", "unverified"), {"status": "timeout"}, None]))
        second = dict(zip(keys, [{"status": "memory_limit"}, ok(2, "b", "unverified", 1), ok(1, "c"), None]))
        bags = {keys[0]: first[keys[0]]["typed"], keys[2]: second[keys[2]]["typed"]}
        rows = {slot: first if slot.startswith("P") else second for slot in analysis.ORDER}
        labels = {slot: {k: analysis.primary(r, bags.get(k)) for k, r in values.items()}
                  for slot, values in rows.items()}
        pairs = analysis.pairs(rows, labels, keys)
        self.assertEqual(len(pairs), 6)
        for mode in analysis.MODES:
            result = pairs[f"P-{mode}/X-{mode}"]
            self.assertEqual(result["transitions"]["unattempted->unattempted"], 1)
            self.assertEqual(result["transitions"]["timeout->verified_match"], 1)
            self.assertEqual(result["lost_matches"], [keys[0]])
            self.assertEqual(result["gained_matches"], [keys[2]])
            self.assertEqual(result["tied_count_different_answer"], [keys[1]])
            self.assertEqual(sum(result["transitions"].values()), 4)
        labels["P-ids"][keys[0]] = "no_reference"
        with self.assertRaises(ValueError):
            analysis.pairs(rows, labels, keys)

    def test_signed_clocks_and_exact_strict_tail(self):
        keys = ["paths/1", "paths/2", "paths/3"]
        rows = {s: {k: {"ids_ns": n} for k, n in zip(keys, values, strict=True)} for s, values in
                (("P-ids", [10, 10, 10]), ("X-ids", [4, 15, 16]))}
        effect = analysis.contrast(rows, "ids", keys, "native")
        self.assertEqual(effect["over_1_5x"], [keys[2]])
        self.assertEqual(effect["X_minus_P"]["total"], 5)
        self.assertEqual(effect["X_minus_P"]["p50"], 5)


if __name__ == "__main__":
    unittest.main()
