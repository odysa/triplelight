"""Independently priced controls for the native one-allocation experiment."""
from collections import Counter, defaultdict
from copy import deepcopy
import unittest

from phase_replay import CASES
from pressure_collect import decode
from pressure_native import ARMS, expected, metrics


class PressureModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(expected())

    def test_every_prediction_has_a_funded_sequence(self):
        self.assertEqual(len(self.rows), 1800)
        peaks = Counter()
        failures = Counter()
        sizes = defaultdict(set)
        for actual in self.rows:
            result = metrics(actual, actual)
            _, charge, work = actual
            family = work["case"] in CASES
            key = family, work["arm"]
            lease = work["slot"] if work["phase"] else 0
            peaks[key] = max(peaks[key], charge["heap_peak"] + lease)
            failures[key] += result["refused"]
            if work["phase"] and not work["groups"]:
                sizes[key].add(charge["maximum"])
        for arm in ARMS:
            self.assertEqual(peaks[True, arm], 271832 if arm == "forward" else 172673)
            self.assertEqual(peaks[False, arm], 8420 if arm == "extra" else 8826)
            self.assertEqual(failures[True, arm], 0)
            self.assertEqual(failures[False, arm], 2 if arm in ("memory", "both") else 0)
            if arm != "forward":
                self.assertEqual(sizes[True, arm], {0})

    def test_meter_work_and_identity_are_all_checked(self):
        sample = self.rows[-1]
        for index, field in ((0, "probes"), (1, "heap_peak"), (1, "live"), (2, "groups")):
            changed = deepcopy(sample)
            changed[index][field] += 1
            with self.assertRaises(ValueError):
                metrics(changed, sample)
        with self.assertRaises(ValueError):
            decode(b"scope_index\n")
