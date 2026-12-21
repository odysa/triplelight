import copy
from pathlib import Path
import unittest

from packed_controls import check_suite, encoded, no_carry, parse, replay


ROOT = Path(__file__).resolve().parents[1] / "results"
LEDGERS = ROOT / "vldb-packed-controls"
REFERENCE = ROOT / "vldb-packed-v5/reference.json"


class ControlCheck(unittest.TestCase):
    def test_synthetic_schedule_and_oracle_do_not_trust_the_recorded_answers(self):
        doc = parse((LEDGERS / "carry/multi-carry.json").read_bytes())
        changed = copy.deepcopy(doc)
        changed["attempts"].pop()
        with self.assertRaises(ValueError):
            check_suite(changed, "multi")
        changed = copy.deepcopy(doc)
        changed["reference"]["answers"]["25-cluster"] = [1, "0" * 64]
        with self.assertRaises(ValueError):
            check_suite(changed, "multi")

    def test_wd_bad_replay_count_and_bad_digest_are_rejected(self):
        proof = parse(REFERENCE.read_bytes())["cases"]
        before, after = [parse((LEDGERS / f"search/wd-{name}.json").read_bytes())
                         for name in ("control", "restart")]
        for counter in (True, False):
            changed = copy.deepcopy(after)
            row = next(r for r in changed["attempts"]["http.stream"]
                       if isinstance(r[0], list) and r[2].get("frames.replays"))
            if counter:
                row[2]["frames.replays"] += 1
            else:
                row[0][1] = "0" * 64
            with self.assertRaises(ValueError):
                no_carry(before, changed, proof)

    def test_complete_replay(self):
        data = replay(LEDGERS, REFERENCE)
        self.assertEqual(encoded(data), (LEDGERS / "checked.json").read_bytes())
        self.assertFalse(data["issues"])
        self.assertEqual(len(data["files"]), 28)
        self.assertEqual(len(data["against_primary"]), 48)
