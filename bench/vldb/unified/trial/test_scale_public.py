"""Keep receipt rejection, timeout accounting and Pareto ties in the release gate."""

import json
import unittest

import scale_capture
import scale_public as study


class FrozenScale(unittest.TestCase):
    def test_complete_replay(self):
        rows = study.report()
        self.assertEqual(
            (json.dumps(rows, sort_keys=True, indent=2) + "\n").encode(),
            (study.FOLDER / "report.json").read_bytes(),
        )
        self.assertEqual(
            rows["operations"]["timings"], {"ok": 29274, "not_started": 1394}
        )
        self.assertEqual(rows["scans"]["timings"], {"ok": 696, "not_started": 1856})
        self.assertEqual(set(rows["complete"]["worst"]), {"A", "B", "C"})
        self.assertEqual(rows["unique"], 693)
        self.assertEqual(len(rows["builders"]), 8)
        for panel, total in [("main", 612), ("broad", 264)]:
            partial = list(rows["interrupted"][panel].values())
            self.assertEqual(sum(p["flushed"] for p in partial), total)
            self.assertFalse(any(p["mismatches"] for p in partial))
        last = rows["interrupted"]["main"]["01-F-runs-reverse"]
        self.assertEqual(last["next_slot"]["rows"], 2_975_397)
        self.assertIsNone(
            rows["interrupted"]["broad"]["00-F-runs-reverse"]["next_slot"]
        )
        for entry in rows["broad_scans"].values():
            proof, cold, warm = entry["phases"]
            if proof["status"] == "ok":
                for sample in cold, warm:
                    self.assertEqual(sample["rows_emitted"], 791_225_867)

    def test_manifest_and_member_are_both_bound(self):
        with self.assertRaisesRegex(ValueError, "inventory"):
            scale_capture.index(b"{}")
        with self.assertRaisesRegex(ValueError, "changed evidence"):
            scale_capture.content(
                b"ABC", "example", {"bytes": 3, "sha256": scale_capture.digest(b"abc")}
            )

    def test_tie_and_incomparable_survive(self):
        p = {"a": [1, 3], "b": [1, 3], "c": [3, 2], "worse": [2, 4]}
        self.assertEqual(study.frontier(p), ["a", "b", "c"])
        self.assertEqual(study.frontier({}), [])


if __name__ == "__main__":
    unittest.main()
