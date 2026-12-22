"""Rebuild and challenge all recorded charge ranges, including negative cases."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest

from cache_replay import ARCHIVE, independently_certify, read, replay


class CacheRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = read(ARCHIVE)
        cls.report = replay(cls.data)
        cls.models = cls.report["models"]

    def test_archive_and_complete_schedule(self):
        self.assertEqual(sha256(ARCHIVE.read_bytes()).hexdigest(),
                         "c63f48f67e044854e48e3bfbb5abd8e1ddaad771822032d4c5a53739e2888b61")
        body = json.dumps(self.report, sort_keys=True, indent=2)+"\n"
        self.assertEqual(sha256(body.encode()).hexdigest(),
                         "0ed14a8b0f2980680853e3f36302b65ce265df009eb3485714190deebc116c2e")
        self.assertEqual(self.report["menus"], 592)
        self.assertEqual(self.report["baseline"], 220)
        self.assertEqual(sum(v["sampled"] for v in self.models.values()), 740)
        self.assertEqual(self.report["excluded"][0]["states"],
                         dict(decline=144, full=23, uncertain=3))
        for result in self.models.values():
            for panel in result["checks"].values():
                self.assertEqual(sum(panel.values()), 234718)
                self.assertNotIn("censored", panel)

    def test_negative_and_disconnected_ranges(self):
        self.assertEqual(self.models["interior"]["checks"]["partial_strict"], {"excluded": 234718})
        self.assertEqual(self.models["edges"]["checks"]["partial_strict"]["ambiguous"], 47090)
        for model in ("enclosing", "first"):
            ranges = self.models[model]["intervals"]
            self.assertEqual(ranges["partial_strict"], [[0, 3968, "excluded"], [3969, 28147, "guaranteed"],
                                                         [28148, 234717, "excluded"]])
            self.assertEqual(ranges["whole_strict"][1], [3969, 23579, "guaranteed"])
            self.assertEqual(ranges["partial_neutral"][1:4], [
                [491, 29924, "guaranteed"], [29925, 39880, "excluded"], [39881, 43961, "guaranteed"]])

    def test_boundary_and_clipping_witnesses(self):
        common = self.models["enclosing"]["landmarks"]
        self.assertEqual(common["28147"]["guaranteed"]["partial"]["best"],
                         dict(calls=219, charged=28099, bytes_saved=122683, entries=3))
        for bound in ("possible", "guaranteed"):
            self.assertEqual(common["32768"][bound]["partial"]["best"]["calls"], 221)
        first = self.models["first"]["landmarks"]["65536"]
        self.assertEqual(first["guaranteed"]["partial"]["best"],
                         dict(calls=229, charged=60882, bytes_saved=966887, entries=2))
        self.assertEqual(first["possible"]["partial"]["best"]["bytes_saved"], 968322)

    def test_reject_tampered_options_and_bad_ranges(self):
        broken = deepcopy(self.data)
        stamp = next(iter(broken["menus"]))
        broken["menus"][stamp] = []
        with self.assertRaisesRegex(ValueError, "invalid menu"):
            replay(broken)
        row = {k: dict(whole=dict(strict=1)) for k in ("possible", "guaranteed")}
        with self.assertRaisesRegex(ValueError, "not certified"):
            independently_certify({0: row, 2: row}, "whole", "strict", 2, [[0, 2, "guaranteed"]])
