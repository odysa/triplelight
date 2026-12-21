"""Direct weighted execution on synthetic requests only."""

from copy import deepcopy
import json
from pathlib import Path
import os
import struct
from tempfile import TemporaryDirectory
from unittest import TestCase

import audit
import campaign
import credit
import funded


class TestAudit(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        root = Path(cls.temp.name)
        rows = {(i, 7, (i + 1) % 17) for i in range(17)}
        rows.update(
            (s, 7, t)
            for s, t in [
                (0, 2),
                (1, 7),
                (2, 9),
                (5, 6),
                (5, 10),
                (5, 11),
                (19, 20),
                (22, 22),
            ]
        )
        rows.update((s, 8, s) for s in range(11))
        cls.rows = root / "spo"
        cls.rows.write_bytes(b"".join(struct.pack("<3Q", *t) for t in sorted(rows)))
        cls.exe = Path(os.environ["HEAD_EXE"])
        cls.image = root / "image"
        campaign.command([cls.exe, "build", cls.rows, cls.image])
        cls.packet = campaign.command(
            [os.environ["HEAD_ORACLE"], cls.rows, 7], json.loads
        )["counters"]
        cls.cases = {
            (s, k): campaign.query(cls.exe, cls.image, cls.packet, k, s)["counters"]
            for s in audit.SCHEDULES + credit.SCHEDULES + funded.SCHEDULES
            for k in ("cache", "product")
        }

    def compare(self, schedule="paired", change=None):
        product = deepcopy(self.cases[schedule, "product"])
        if change is not None:
            change(product)
        return audit.compare(
            self.packet, schedule, self.cases[schedule, "cache"], product
        )

    def test_all_chains_and_work(self):
        for schedule in audit.SCHEDULES:
            edges = self.compare(schedule)
            audit.validate_rows(self.rows, self.packet, edges)
            self.assertGreater(len(edges), 1)

    def test_incorrect_materialization_is_rejected(self):
        def split(r):
            r["rectangle"][0][1] += 1

        def longer(r):
            r["path"][0].append(1)

        def repeat(r):
            r["target"][0][1] += 1

        def order(r):
            r["path"].reverse()

        def writes(r):
            r["proof"]["ids"] -= 1

        for mutate in (split, longer, repeat, order, writes):
            with self.assertRaises(ValueError):
                self.compare(change=mutate)

    def test_missing_edge_or_read_is_rejected(self):
        with self.assertRaises(ValueError):
            audit.validate_rows(self.rows, self.packet, self.compare() | {(1, 7, 1000)})

        def drop_read(r):
            r["work"]["reads"] -= 8

        with self.assertRaises(ValueError):
            self.compare(change=drop_read)

    def test_no_partial_output_on_refusal(self):
        r = campaign.command(
            [self.exe, "product", "paired", self.image, 8, 7, "1,1", "2,1"]
        )["counters"]
        self.assertIn("refusal", r)
        self.assertNotIn("result", r)
        self.assertNotIn("path", r)
        m = (1 << 64) - 1
        r = campaign.command(
            [
                self.exe,
                "product",
                "forward",
                self.image,
                1 << 20,
                7,
                f"1,{m},1,{m}",
                f"2,{m}",
            ]
        )["counters"]
        self.assertEqual(r["refusal"], {"overflow": 1})
        self.assertNotIn("result", r)
        self.assertNotIn("path", r)

    def test_no_uncounted_credit(self):
        for schedule in credit.SCHEDULES:
            audit.validate_rows(self.rows, self.packet, self.compare(schedule))
            r = deepcopy(self.cases[schedule, "cache"])
            charged = credit.measure(schedule, r)
            self.assertLessEqual(2 * charged["lower"], charged["paid"])
            r["meter"]["service"] += 1
            with self.assertRaises(ValueError):
                credit.measure(schedule, r)

    def test_pending_prices_cover_only_unfinished_lookups(self):
        audit.validate_rows(self.rows, self.packet, self.compare("funded"))
        scalar = self.cases["funded", "cache"]
        bill = funded.measure(scalar)
        self.assertEqual(bill["paid"] + bill["pending"], 2 * bill["lower"])
        for group, key in (
            ("funding", "left"),
            ("left_units", "largest"),
            ("meter", "service"),
        ):
            forged = deepcopy(scalar)
            forged[group][key] += 32
            with self.assertRaises(ValueError):
                funded.measure(forged)

    def test_same_frozen_inputs_are_required(self):
        def row(schedules):
            calls = {
                f"{s}_{m}": dict(counters=self.cases[s, m])
                for s in schedules
                for m in ["cache", "product"]
            }
            return dict(
                name="test",
                packet=self.packet,
                source="test",
                image="demo",
                bytes=self.image.stat().st_size,
                cases=calls,
            )

        prior = row(audit.SCHEDULES)
        current = row(credit.SCHEDULES)
        record = credit.compare(prior, current)
        self.assertLessEqual(record["sliced"]["upper"], record["credit"]["upper"])
        later = row(funded.SCHEDULES)
        bounds = funded.compare(prior, current, later)
        self.assertLessEqual(bounds["joint_lower"], bounds["joint_upper"])
        self.assertLessEqual(bounds["joint_upper"], record["sliced"]["upper"])
        later["image"] = "corrupted"
        with self.assertRaises(ValueError):
            funded.compare(prior, current, later)
        current["image"] = "changed"
        with self.assertRaises(ValueError):
            credit.compare(prior, current)
