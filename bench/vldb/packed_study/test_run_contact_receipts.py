"""Audit the local primary ceiling, its matched-cap controls and unchanged link cases."""
from copy import deepcopy
import unittest

from run_contact_replay import COPY, compare
from run_contact_check import ROOT, check, load, panel_check, validate


class ContactReceipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = load(ROOT/"run-contact.json")
        cls.old = load(ROOT/"run-prices.json")["main"]
        cls.values = check()

    def test_credited_bounds(self):
        self.assertEqual(self.values["262144"], {
            "64": [[3988265, 3789212, 3788851, 3788851], [6718157, 6159544, 6159466, 6159466],
                   [7989173, 7147918, 7147736, 7147736]],
            "256": [[445567, 3611, 2810, 2810], [2316767, 53896, 53133, 53133],
                    [2355845, 57250, 56705, 56705]],
        })
        self.assertEqual(self.values["249802"], {
            "64": [[3996927, 3787949, 3787949, 3787949], [6742733, 6154880, 6154880, 6154880],
                   [8026037, 7144147, 7144147, 7144147]],
            "256": [[464773, 1439, 1439, 1439], [2415071, 28974, 28974, 28974],
                    [2454149, 33672, 33672, 33672]],
        })

    def test_absent_bridges(self):
        for row in self.doc["main"]["additions"]:
            self.assertEqual(row[-1], 0)
            self.assertEqual(row[7], row[8])
        stats = self.doc["main"]["stats"]
        self.assertEqual((stats["tests"], stats["stricter"], stats["extra"]), (1134, 2, 599))

    def test_false_credit_and_coverage(self):
        altered = deepcopy(self.doc["main"])
        altered["additions"][0][5] += 1
        with self.assertRaisesRegex(ValueError, "primary bonus"):
            panel_check(altered, self.old)
        altered["stats"]["cells"] = 240000001
        with self.assertRaisesRegex(ValueError, "coverage"):
            panel_check(altered, self.old)

    def test_reject_tighter_value(self):
        altered = deepcopy(self.doc["main"])
        altered["bounds"]["262144"]["256"][2][-1] -= 1
        with self.assertRaisesRegex(ValueError, "incorrect intersection"):
            panel_check(altered, self.old)

    def test_distinct_release_identity(self):
        with self.assertRaisesRegex(ValueError, "unregistered worker"):
            validate(load(COPY))
        compare(COPY)
        with self.assertRaisesRegex(ValueError, "replay source"):
            compare(ROOT/"run-contact.json")

    def test_worker_guard(self):
        altered = deepcopy(self.doc)
        altered["resources"]["peak_rss"] = 121 << 20
        with self.assertRaisesRegex(ValueError, "worker limit"):
            validate(altered)


if __name__ == "__main__":
    unittest.main()
