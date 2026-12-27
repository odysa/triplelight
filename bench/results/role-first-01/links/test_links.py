"""Check the negative result and rejection of altered evidence."""

import copy
import unittest

import links_replay as replay


class TestLinks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base, cls.reg, cls.rows, cls.pilot = replay.load()
        cls.measured, cls.summary = replay.verify(cls.base, cls.reg, cls.rows, cls.pilot)

    def test_complete(self):
        self.assertEqual(len(self.pilot), 40)
        self.assertEqual(len(self.measured), 3025)
        self.assertEqual(sum(not c["block"] for c in self.measured), 275)
        self.assertEqual(len(self.summary), 59)
        self.assertTrue(all(not g["excluded"] for g in self.summary.values()))

    def test_pooled_and_individual_disagreement(self):
        checks = replay.diagnostics(self.rows, self.measured, self.summary)
        self.assertEqual(checks["omitted_block"], 3)
        for name, d in checks["groups"].items():
            g = self.summary[name]
            ordinary = name.startswith("ordinary")
            self.assertEqual(g["count_ns"]["local/both"]["wins"], 0)
            self.assertEqual(g["count_ns"]["FX/local"]["wins"], 10 if ordinary else 0)
            self.assertLess(d["remaining"]["count_ns"]["local/both"]["median"], 1)
            self.assertLess(d["without_block"]["local/both"]["high"], 1)
            self.assertEqual(len(d["varying_meeting_probes"]), 20 if ordinary else 0)
            if ordinary:
                self.assertEqual(d["panel_wins"]["local/both"], 8 if name.endswith("role") else 10)
                self.assertGreater(g["link_hits"]["local/both"]["low"], 1)
                self.assertLess(g["read_bytes"]["local/both"]["high"], 1)

    def test_citations_share(self):
        groups = replay.diagnostics(self.rows, self.measured, self.summary)["groups"]
        for layout, expected in (("role", 0.8383), ("joint", 0.8513)):
            g = groups["ordinary/" + layout]
            self.assertEqual(g["omitted"], layout + "-citations")
            self.assertAlmostEqual(g["omitted_count_share"]["local"]["median"], expected, places=4)

    def test_positions(self):
        ledger = list(replay.position_log(self.pilot + self.rows))
        self.assertEqual(len(ledger), 3065)
        positions = {}
        for v in ledger:
            key = (v["phase"], v["panel"], v["block"])
            self.assertEqual(positions.setdefault(key, v["positions"]), v["positions"])
            self.assertEqual(
                v["positions"], v["decoded"] + v["same_side_hits"] + v["links"].get("inverse_hits", 0)
            )
        self.assertEqual(len(positions), 613)

    def test_eligibility(self):
        # A missing arm invalidates that whole product across the five series.
        labels = self.summary["ordinary/role"]["included"]
        calls = {(x["panel"], x["arm"], x["block"]): x for x in self.measured if x["block"]}
        del calls[labels[0], "empty", 9]
        self.assertEqual(replay.summarize(calls, labels)["excluded"], labels[:1])

    def test_missing_pilot(self):
        with self.assertRaisesRegex(ValueError, "inventory"):
            replay.check_rows(self.base, self.reg, self.pilot[1:], pilot=True)

    def test_assignment(self):
        rows = self.rows[:]
        rows[1], rows[2] = rows[2], rows[1]
        with self.assertRaisesRegex(ValueError, "assignment"):
            replay.check_rows(self.base, self.reg, rows)

    def test_validation(self):
        for slot, path, value, error in (
            (1, "process.status", "timeout", "process"),
            (1, "worker.projection", "Cover", "configuration"),
            (1, "worker.mass", "-1", "oracle"),
            (1, "worker.search.rounds", -1, "oracle"),
            (1, "worker.links.seeded", 1, "local inverse"),
            (1, "worker.links.installed", 1, "stores"),
            (1, "worker.links.capacity_bytes", 131073, "link memory"),
            (1, "worker.search.work.decoded", 1, "decoded positions"),
            (2, "worker.links.requested", ["local", 131072], "link fields"),
            (2, "worker.links.refused", 1, "stores"),
            (2, "worker.search.seeks", 3, "matched search"),
            (4, "worker.links.lookups", 1, "lookups"),
            (4, "worker.ns", 0, "clock"),
            (4, "worker.ns", 1, "capture seal"),
        ):
            with self.subTest(slot=slot, path=path):
                rows = self.rows[:]
                node = rows[slot] = copy.deepcopy(rows[slot])
                *keys, leaf = path.split(".")
                for key in keys:
                    node = node[key]
                node[leaf] = value
                with self.assertRaisesRegex(ValueError, error):
                    replay.check_rows(self.base, self.reg, rows)

    def test_zero_denominator(self):
        self.assertIsNone(self.summary["ordinary/role"]["link_inverse_hits"]["FX/local"])


if __name__ == "__main__":
    unittest.main()
