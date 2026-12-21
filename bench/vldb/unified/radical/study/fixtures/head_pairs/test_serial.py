"""Retired-clock controls. The real-data replay is registered separately."""

from copy import deepcopy
from unittest import TestCase

import audit
import campaign
import serial
import test_paged
import union


class TestSerial(TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = test_paged.PageTest
        fixture.setUpClass()
        cls.addClassCleanup(fixture.doClassCleanups)
        cls.higher, cls.pages = fixture.prior, fixture.cases
        cls.rows, cls.packet = fixture.rows, fixture.packet
        cls.calls = {
            f"{s}_{m}": serial.query(fixture.exe, fixture.image, cls.packet, s, m)
            for s, m in serial.KEYS
        }

    def test_positive_cycle_all_modes(self):
        report, edges = serial.compare(self.calls, self.higher, self.pages)
        self.assertTrue(all(report["status"].values()))
        self.assertEqual(report["verified"], 311)
        audit.validate_rows(self.rows, self.packet, edges)

    def test_reject_missing_costs_and_ancestry(self):
        for group, key in [
            ("retire", "probes"),
            ("retire", "links"),
            ("retire", "roots"),
            ("paging", "populated"),
            ("paging", "page_bytes"),
            ("work", "sorted"),
        ]:
            with self.subTest(group=group, key=key):
                changed = deepcopy(self.calls)
                changed["reverse_product"]["counters"][group][key] += 1
                with self.assertRaises(ValueError):
                    serial.compare(changed, self.higher, self.pages)

    def test_queue_eviction_without_alias_replay_is_invalid(self):
        altered = deepcopy(self.calls)
        altered["forward_product"]["counters"]["retire"]["cleared"] -= 1
        with self.assertRaises(ValueError):
            serial.compare(altered, self.higher, self.pages)
        altered = deepcopy(self.calls)
        altered["forward_cache"]["counters"]["cache"]["small"] += 1
        with self.assertRaises(ValueError):
            serial.compare(altered, self.higher, self.pages)

    def test_full_topology_matrix(self):
        self.assertEqual(union.exhaustive(), (100724, 205984))

    def test_unsupported_bilateral_commands(self):
        f = test_paged.PageTest
        for name in ("paired", "credit", "sliced", "funded"):
            with self.assertRaises(ValueError):
                campaign.query(f.exe, f.image, f.packet, "product", "serial-" + name)
