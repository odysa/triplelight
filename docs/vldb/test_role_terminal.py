"""Pressure claims use the simultaneous cuts, including setup and fallback."""

from unittest import TestCase
import json

from . import role_terminal as t


class Body(TestCase):
    def test_registered_products(self):
        data = json.loads(t.PACKET.read_bytes())
        rows = t.verify(data)
        self.assertEqual(rows["panels"]["n"], 1248)
        self.assertEqual(rows["extras"]["n"], 960)
        self.assertEqual(rows["extras"]["wide"], 16)
        for stats in rows.values():
            self.assertLessEqual(stats["boxed_after"]*360, stats["boxed_before"]*368)
            self.assertLessEqual(stats["with_tables_after"]*360, stats["with_tables_before"]*368)

    def test_each_cut_bound(self):
        data = json.loads(t.PACKET.read_bytes())
        for family in ("panels", "extras"):
            for name, lines in data[family].items():
                for key, row in t.decode(lines).items():
                    if row["largest_axis"] > 128:
                        continue
                    with self.subTest(panel=name, trial=key):
                        present = row["present"]
                        tax = 8*present
                        refund = 336*row["closed"]
                        self.assertLessEqual(row["boxed"]-row["stored"], tax)
                        self.assertGreaterEqual(row["boxed"]-row["stored"], tax-refund)
                        self.assertLessEqual(row["with_tables"]-row["old_with_tables"], tax)
                        if not row["closed"]:
                            self.assertEqual(row["boxed"]-row["stored"], tax)

    def test_drop_old_peak_only(self):
        # Arithmetic cuts with 16-byte registers. Two roots close
        # before the 50th opens. No particular graph is assumed.
        cuts = ((49, 0), (49, 1), (49, 2), (50, 2))
        original = [368*n for n, _ in cuts]
        changed = [376*n-336*c for n, c in cuts]
        self.assertLess(changed[-1], max(original))
        self.assertGreater(max(changed), max(original))
