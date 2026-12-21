"""Reject incomplete schedules, altered priming and stale identities in follow-up evidence."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import unittest

from followups import check, report

ROOT = Path(__file__).resolve().parents[2] / "results/vldb-packed-followups"


class Followups(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.multi = json.loads(gzip.decompress((ROOT / "multi.json.gz").read_bytes()))

    def test_replay_every_campaign(self):
        actual = report(ROOT)
        self.assertEqual(actual, json.loads((ROOT / "report.json").read_bytes()))
        panels = [p for item in actual.values() for p in item["panels"].values()]
        self.assertEqual(len(panels), 30)
        self.assertEqual(sum(p["attempts"] for p in panels), 762)
        self.assertEqual(sum(p["query_visits"] for p in panels), 8292)

    def test_changed_prologue(self):
        changed = deepcopy(self.multi)
        changed["panels"]["prime-adaptive"]["reference"]["prologue"].reverse()
        with self.assertRaisesRegex(ValueError, "priming"):
            check(changed, "multi")

    def test_repeated_binary(self):
        changed = deepcopy(self.multi)
        changed["binaries"]["candidate"] = changed["binaries"]["legacy"]
        with self.assertRaisesRegex(ValueError, "identical"):
            check(changed, "multi")

    def test_wrong_warmup_or_failed_pass(self):
        for mutate in ("short", "failed", "typed"):
            changed = deepcopy(self.multi)
            last = changed["panels"]["first"]["attempts"][-1]
            if mutate == "short":
                last["queries"]["35-emit"]["warmup_ms"].pop()
            elif mutate == "typed":
                last["queries"]["35-emit"]["rows_sha256"][0] += 1
            else:
                last["success"] = False
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                check(changed, "multi")
