"""Preserve refusals, view ceilings and the external diagnostic counterexample."""
import gzip
from hashlib import sha256
import json
import unittest

from check_output import RESULTS
from quota_ablation import adversary, without_calls
from terminal_quota import compare

FOLDER = RESULTS/"vldb-pos-quotas-v1"


class Release(unittest.TestCase):
    def test_prospective_cases(self):
        raw = gzip.decompress((FOLDER/"choices.json.gz").read_bytes())
        self.assertEqual(sha256(raw).hexdigest(),
                         "b28219b4d106fa89b3030fab909d5223a0fda7fb18e9e053571ed6c182ee4ef9")
        data = json.loads(raw)
        self.assertEqual(len(data["inputs"]), 53)
        refusals = 0
        for row in data["inputs"].values():
            plan = row["plans"]
            refusals += int(not plan["early"]["feasible"])
            for key in ("calls", "views", "inserted"):
                self.assertLessEqual(plan["both"][key], plan["baseline"][key])
            self.assertEqual(plan["both"]["additional_calls"], 0)
        self.assertEqual(refusals, 6)
        self.assertEqual(data["totals"]["measured"]["both"]["inserted_lower"], 14)

    def test_additional_boundary(self):
        record = json.loads((FOLDER/"ablation.json").read_bytes())
        self.assertEqual(record["totals"], dict(cases=54, strict_copy_saving=1, request_violations=1))
        witness = record["changes"]["additional-adversary"]
        trace = adversary()
        self.assertEqual(witness["frames"], len(trace.sizes))
        self.assertEqual(witness["both"], compare(trace)["both"])
        self.assertEqual(witness["relaxed"], without_calls(trace))
        self.assertEqual((witness["both"]["calls"], witness["relaxed"]["calls"]), (50, 51))
