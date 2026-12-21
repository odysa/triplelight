"""Recheck authenticated measurements, including deliberately damaged copies."""

import json
import unittest
from .report import nondominated
from .verify import PACKETS, audit, full_sizes, open_run, process, stream


class ReceiptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matrix = open_run("compact")["matrix"]
        cls.data = cls.matrix["runs"]
        cls.base = json.loads(cls.matrix["design"])["native"]
        cls.gold = json.loads((PACKETS / "compact/expected.json").read_bytes())

    def test_arm_and_slot_coverage(self):
        for graph in ("compact", "expanded"):
            base, mixed, positive, obs = audit(graph)
            self.assertEqual((len(mixed), len(positive), len(obs)), (755, 106, 25))
            self.assertEqual(
                base["native_bytes"],
                base["dictionary_bytes"] + base["manifest_bytes"] + base["index_bytes"],
            )
            self.assertEqual(len(obs["native"]), 2)
            for family in [
                ["D-priced", "D-pair", "D-word", "D-rows"],
                ["E-anchors", "E-anchors-fold"],
            ]:
                self.assertEqual(
                    len(
                        {
                            obs[a][0]["receipt"]["phases"][0]["image"]["sha256"]
                            for a in family
                        }
                    ),
                    1,
                )

    def test_tampered_build_or_policy(self):
        run = self.data["00-D-rows"]
        receipt = json.loads(run["receipt"])
        for change in [
            dict(settings={}),
            dict(arm="D-word"),
            dict(phases=receipt["phases"][1:]),
        ]:
            with self.assertRaises(ValueError):
                process(
                    "D-rows",
                    dict(run, receipt=json.dumps(dict(receipt, **change))),
                    self.gold,
                    self.base,
                )
        with self.assertRaises(ValueError):
            process(
                "D-rows",
                dict(run, image=self.data["00-A"]["image"]),
                self.gold,
                self.base,
            )

    def test_failed_read_is_not_a_completed_start(self):
        run = self.data["00-C"]
        obj = json.loads(run["receipt"])
        obj["phases"][-1]["status"] = "timeout"
        with self.assertRaises(ValueError):
            process("C", dict(run, receipt=json.dumps(obj)), self.gold, self.base)

    def test_equal_count_is_insufficient(self):
        raw = self.data["00-native"]["phases"][0]["stdout"]
        header, first, *other = raw.splitlines()
        for field in ("fold", "sha256", "rows", "scalar"):
            changed = json.loads(first)
            changed[field] = "invalid"
            with self.assertRaises(ValueError):
                stream(
                    "native",
                    "\n".join([header, json.dumps(changed), *other]),
                    self.gold,
                    True,
                    full_sizes(self.base),
                )

    def test_frontier_requires_strict_gain_and_equal_dimension(self):
        self.assertEqual(
            nondominated(dict(a=[1, 1], b=[1, 1], c=[1, 2], d=[0, 3])), ["a", "b", "d"]
        )
        with self.assertRaises(ValueError):
            nondominated(dict(a=[1, 2], b=[1]))
