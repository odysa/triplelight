"""Check the paired exposure, safety failures and independent native geometry receipts."""
from collections import Counter
import json
import unittest

from bank_replay import FILE, read, summary
from bank_study import FILE as CREDIT, PRIOR, PROTOCOL, native
from audit_pack import same
from prepare import digest


class Receipt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = read(FILE)
        cls.panel = summary(cls.data)

    def test_control_and_output(self):
        self.assertEqual(digest(CREDIT.read_bytes()), PRIOR)
        self.assertEqual((self.data["protocol"], self.data["control"]), (PROTOCOL, PRIOR))
        self.assertEqual(digest(FILE.read_bytes()),
                         "2ac77ba6f2323359746a5c9c19e72b6d10ad87dc4c30eef218c82e39f2ec6eff")
        out = (json.dumps(self.panel, sort_keys=True, indent=2) + "\n").encode()
        self.assertEqual(digest(out), "7445cc37645a867a14e62ab9cebd3642ddc1c040aaa12629afeb757055d250fb")

    def test_original_classification_survives(self):
        for e in ("U", "E"):
            common = self.panel["paired_" + e]
            prior = self.panel["positive_" + e]
            self.assertEqual((common["schedules"], common["safe_fallback"]), (102, 0))
            self.assertEqual((prior["schedules"], prior["safe_fallback"]), (252, 4))
            self.assertEqual(prior["best_bytes"], 4 * 15666)
            self.assertEqual(self.panel["all_" + e]["complete_unsafe"], 550)

    def test_prefix_refusals(self):
        for endpoint in (2, 3):
            unsafe = []
            for row in self.data["rows"]:
                x = row[endpoint]
                self.assertFalse(x["safe"]["deficits"])
                self.assertFalse(x["shared"]["copied"])
                self.assertEqual(x["shared"]["bypass"], x["volume"])
                bad = x["greedy"]["deficits"]
                if bad:
                    unsafe.append((row[0], bad[0], len(bad)))
            self.assertEqual(unsafe, [(["reverse", 4, 0, 154], [58, 1], 112),
                                      (["reverse", 4, 0, 158], [58, 1], 102)])

    def test_plans_and_regressions(self):
        self.assertTrue(same(native(), self.data["native"]))
        rows = self.data["native"]
        shifts = Counter()
        for a, b in zip(rows[::2], rows[1::2], strict=True):
            self.assertEqual(a[:2], b[:2])
            self.assertEqual(a[3]["groups"], b[3]["groups"])
            left = a[3]["best"][2]
            right = b[3]["best"][2]
            shifts[(right > left) - (right < left)] += 1
            for entry in (a, b):
                data = entry[3]
                self.assertLessEqual(data["best"][0], 1)
                self.assertLess(data["best"][2], data["scratch"])
        self.assertEqual(shifts, {-1: 4, 0: 38, 1: 6})
