"""Reject double counting, changed status classes and malformed conditional ceilings."""

import unittest

from . import delivery


class Delivery(unittest.TestCase):
    def setUp(self):
        self.data = delivery.load("wd-output-limits/calibrated.json")

    def test_disjoint(self):
        rows = delivery.coverage(self.data)
        self.assertEqual([sum(row) for _, row in rows], [2658, 752])
        self.assertEqual([row[0] for _, row in rows], [1211, 0])
        self.assertEqual([row[3] for _, row in rows], [29, 1])

    def test_calibration(self):
        delivery.calibrated(self.data)
        self.data["agreement"]["exact_inputs"]["extended"] = 2
        with self.assertRaises(ValueError):
            delivery.calibrated(self.data)

    def test_conditional(self):
        self.data["corpus"]["combined_comparison_ceiling"] += 1
        with self.assertRaises(ValueError):
            delivery.coverage(self.data)

    def test_reclassification(self):
        statuses = self.data["attempts"]["full-crj1-http-meeting"]["statuses"]
        statuses["memory_limit"]["blank"] -= 1
        statuses["memory_limit"]["within_rows"] += 1
        with self.assertRaises(ValueError):
            delivery.coverage(self.data)

    def test_status_types(self):
        self.data["attempts"]["full-crj1-ids-meeting"]["statuses"]["ok"]["within_rows"] = 1211.0
        with self.assertRaises(ValueError):
            delivery.coverage(self.data)

    def test_higher_heap_diagnostic(self):
        packet = delivery.load("wd-output-limits/paths-extended.json")
        self.assertEqual(delivery.paths(packet), (("Assigned", (1211, 1216, 30, 29, 172)),
                                                  ("Memory", (0, 575, 30, 1, 146))))
        for field, wrong in (("diagnostic", False), ("controls", 0), ("failed_heap_credit", 1)):
            packet = delivery.load("wd-output-limits/paths-extended.json")
            packet["cumulative"]["evidence"]["path_repeat"]["receipt"][field] = wrong
            with self.assertRaisesRegex(ValueError, "incorrect path calibration"):
                delivery.paths(packet)

    def test_overlapping_lengths(self):
        packet = delivery.load("wd-output-limits/paths-extended.json")
        packet["stages"]["repeat"]["corpus"]["independent_excluded"] += 20
        with self.assertRaisesRegex(ValueError, "double-counted paths"):
            delivery.paths(packet)

    def test_optional_overlaps(self):
        source = delivery.load("wd-output-limits/paths-extended.json")
        exact = delivery.load("wd-output-limits/path-equalities.json")
        packet = delivery.load("wd-output-limits/wildcard.json")
        self.assertEqual(delivery.advanced(source, exact, packet),
                         (("Assigned", (1211, 1269, 30, 29, 119)),
                          ("Memory", (0, 628, 30, 1, 93))))
        packet["classified"]["exposure"]["new_wildcard"] += 1
        with self.assertRaisesRegex(ValueError, "OPTIONAL overlap"):
            delivery.advanced(source, exact, packet)
        packet["classified"]["exposure"]["new_wildcard"] -= 1
        packet["cumulative"]["evidence"]["path_formula"]["parent"] = "changed"
        with self.assertRaisesRegex(ValueError, "replaced earlier evidence"):
            delivery.advanced(source, exact, packet)
