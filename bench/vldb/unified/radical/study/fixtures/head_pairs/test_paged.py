"""Replay controls on a synthetic nontrivial cycle, with no training graph I/O."""

from copy import deepcopy
import json
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import audit
import campaign
import paged
import resident


def cycle_worker(args, parse=audit.fields):
    """Real worker and RSS with test-only values for the Darwin envelope.

    The cycle tests exercise result and admission checks. They never
    persist these records or feed a measured replay.
    """
    row = campaign.command(args, parse)
    return dict(row, footprint=1, group_rss=0, samples=0, virtual=0)


class PageTest(TestCase):
    @classmethod
    def setUpClass(cls):
        # Use the same portable fixture on both platforms. Keep the
        # Darwin observer and its signed real-data receipts unchanged.
        cls.enterClassContext(patch.object(resident, "worker", cycle_worker))
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        root = Path(temp.name)
        cls.exe = Path(os.environ["HEAD_EXE"])
        cls.rows, cls.image = root / "cycle", root / "image"
        # A path that crosses both page layouts and wraps to its start.
        cls.rows.write_bytes(
            b"".join(struct.pack("<3Q", x, 7, (x + 1) % 311) for x in range(311))
        )
        campaign.command([cls.exe, "build", cls.rows, cls.image])
        packet = resident.worker([os.environ["HEAD_ORACLE"], cls.rows, 7], json.loads)
        cls.packet = packet["counters"]
        old, new = {}, {}
        for s, m in paged.KEYS:
            key = f"{s}_{m}"
            old[key] = campaign.query(cls.exe, cls.image, cls.packet, m, s)
            new[key] = paged.query(cls.exe, cls.image, cls.packet, s, m)
        cls.prior = dict(packet=json.dumps(cls.packet), cases=old)
        cls.cases = new

    def test_replays_the_flat_search(self):
        report, edges = paged.compare(self.cases, self.prior)
        self.assertEqual(report["verified"], 311)
        self.assertTrue(all(all(values) for values in report["status"].values()))
        audit.validate_rows(self.rows, self.packet, edges)

    def test_rejects_changed_charges(self):
        row = self.cases["reverse_product"]["counters"]
        for section, key in [
            ("paging", "output"),
            ("paging", "populated"),
            ("paging", "inputs"),
            ("paging", "page_bytes"),
            ("paging", "allocations"),
            ("paging", "fixed"),
            ("proof", "buffer"),
            ("result", "reserved"),
        ]:
            altered = deepcopy(row)
            altered[section][key] += 1
            with self.assertRaises(ValueError):
                paged.ledger(self.packet, altered)
        row = self.cases["forward_cache"]["counters"]
        old = self.prior["cases"]["forward_cache"]["counters"]
        for section, key in [
            ("work", "buffered"),
            ("cache", "refs"),
            ("left", "reached"),
        ]:
            altered = deepcopy(row)
            altered[section][key] += 1
            with self.assertRaises(ValueError):
                paged.replay(old, altered)

    def test_either_form_of_excess_memory_fails(self):
        row = self.cases["paired_cache"]
        paged.timing_guard(row)
        for key in ["peak", "footprint", "group_rss"]:
            with self.assertRaises(ValueError):
                paged.timing_guard({**row, key: audit.RSS})

    def test_unfunded_output_never_publishes_counts(self):
        failed = resident.worker(
            [
                self.exe,
                "product",
                "page-reverse",
                self.image,
                65537,
                self.packet["predicate"],
                "1,1",
                "1,1",
            ]
        )
        self.assertIn("refusal", failed["counters"])
        self.assertFalse({"proof", "result", "path"} & failed["counters"].keys())
