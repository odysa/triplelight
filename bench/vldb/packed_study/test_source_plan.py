"""Seal source arm selection, symmetric processing orders and prior physical costs."""
from collections import Counter, defaultdict
from itertools import permutations
import unittest

from clip_physical import phases
from clip_release import check
from overlap_graph import Layout
from role_checks import records
from role_release import digest, read
from source_collect import SEAL
from source_ledger import Credits, audit, lines
from source_plan import ARMS, PRIOR, fixed
from source_release import paired


class Protocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan, cls.predictions = fixed()
        cls.prior = read(PRIOR)
        cls.graph = Layout(cls.prior["setup"]["snapshot"])
        cls.old = {(item["job"][1], item["job"][2], item["job"][4]): item
                   for item in cls.prior["samples"] if item["job"][3] == "combined"}

    def test_commitment(self):
        self.assertEqual(digest(self.plan), SEAL)
        self.assertEqual(digest(self.predictions), "c8daa1c4ea5db8db5fa8bffc5b80229336ce9ec15ca820f7c6ffc512c79d2923")
        self.assertEqual(self.plan["forecast"], digest(self.predictions))
        self.assertEqual(len({tuple(j) for j in self.plan["jobs"]}), 864)
        self.assertEqual(len(self.predictions), 288)
        self.assertEqual(len(self.plan["oracle"]), 47)
        for name in ("diagnostic", "processing"):
            flags = self.plan[name]
            for arm in ARMS:
                self.assertEqual(flags[arm], dict(flags["off"], TL_PACKED_RETAIN_SOURCE=arm))
                self.assertEqual("TL_PACKED_TRACE" in flags[arm], name == "diagnostic")

    def test_all_rotations(self):
        blocks = defaultdict(list)
        for stage, budget, group, arm, i in self.plan["jobs"]:
            blocks[stage, budget, group, i].append(arm)
        orders = defaultdict(Counter)
        for (stage, budget, group, i), sequence in blocks.items():
            orders[stage, budget, group][tuple(sequence)] += 1
            self.assertIn(i, range(24))
        self.assertEqual(len(orders), 12)
        for trials in orders.values():
            self.assertEqual(trials, {order: 4 for order in permutations(ARMS)})

    def test_prior_and_all_384_observations(self):
        items, predictions = [], []
        for job, group in zip(self.plan["jobs"], self.predictions):
            _, cache, panel, arm, i = job
            if arm == "off":
                items.append(dict(self.old[cache, panel, i], job=job))
                predictions.append(group)
        cases = self.plan["cases"]
        oracle = {tuple(q["names"]): q for q in self.plan["oracle"]}
        rows, report = audit(items, predictions, cases, self.graph, lambda item: check(item, cases, oracle),
                             self.prior["samples"])
        self.assertEqual((len(rows), report["prior_checks"]), (384, 384))
        self.assertFalse(report["prediction_errors"] or report["prior_errors"])

    def test_estimated_credits_and_transfers(self):
        groups = defaultdict(Counter)
        for job, calls in zip(self.plan["jobs"], self.predictions):
            _, cache, panel, arm, _ = job
            for call in calls:
                stats = groups[cache, panel, arm]
                stats.update(call["work"])
                if proof := call["proof"].get("commit"):
                    stats.update(commit_rows=proof["rows"], staging=proof["staging"], discarded=proof["excluded"])
        for cache in (11, 64):
            for panel, saved, reads, occupancy, retained in (
                ("same", 13887, 9, 8352, 2088), ("cross", 17384, 12, 28336, 8096)
            ):
                original = groups[cache, panel, "off"]
                for arm in ("spare", "commit"):
                    row = groups[cache, panel, arm]
                    self.assertEqual((original["bytes"]-row["bytes"], original["reads"]-row["reads"]),
                                     (saved, reads))
                    self.assertEqual((row["source"], row["added"], row["reclaimed"]), (occupancy, retained, 0))
                    self.assertEqual(row["paid"], original["paid"])
                    self.assertEqual(row["high"]-original["high"], occupancy)
                row = groups[cache, panel, "commit"]
                self.assertEqual((row["commit_rows"], row["staging"], row["discarded"]),
                                 (4406, 4096, 0) if panel == "same" else (17626, 16384, 2))

    def test_counterfeits(self):
        old = self.old[11, "same", 4]
        side = self.graph.lists["dense"]
        reply = records(old["samples"])["sample"][0]
        trace = lines(old["events"])[0]
        for injected, reason in (
            ("packed_source_cache state=created bytes=1", "source price"),
            ("packed_source_cache state=released bytes=448", "absent refund"),
            ("packed_source_cache state=hit bytes=0", "uncharged source"),
            ("packed_source_cache state=created bytes=448", "missing ownership proof"),
        ):
            with self.assertRaisesRegex(ValueError, reason):
                Credits(11, "spare").sample(reply, phases(old, 11)[0], trace+[injected], side)
        events = phases(old, 11)[0]
        events["packed_source_owners"].append(dict(state="capture", frames=4))
        events["packed_source_commit"].append(dict(state="stored", rows=512, visible=0, excluded=512, staging=4096))
        with self.assertRaisesRegex(ValueError, "invalid reconstruction"):
            Credits(11, "commit").sample(reply, events,
                trace+["packed_source_cache state=created bytes=448"], side)

    def test_signed_paired_costs_keep_ties_and_skip_incomplete_pairs(self):
        pairs = paired({("f", 0): {"off": 6, "commit": 3}, ("f", 1): {"off": 5, "commit": 8},
                        ("f", 2): {"off": 4, "commit": 4}, ("f", 3): {"off": 1}})
        self.assertEqual(pairs, {"f-commit-off": dict(n=3, total=0, lower=1, equal=1, higher=1,
                                                      minimum=-3, maximum=3, median=0, p95=3)})
