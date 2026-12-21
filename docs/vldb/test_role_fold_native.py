"""Negative controls for the narrow map and suffix settlement replay."""

from copy import deepcopy
import unittest

from . import role_fold_native as audit


class Campaign(unittest.TestCase):
    def test_forecast_fields(self):
        guard, fold = audit.guard, audit.forecast
        label = "joint-ontology"
        key = "Cells", "Meeting", 1
        base = dict(fold.guard.variants(guard.read(fold.guard.PACKET)["panels"][label]))[key]
        prices = dict(fold.variants(guard.read(fold.PACKET)["panels"][label]))[key]["combined"]
        counts, charges, _ = prices
        mass, search, tests = guard.expected("combined", (base[0], base[1], counts, counts))
        search.update(peak_records=counts["peak_records"])
        tests.update(comparisons=1, occupied=600, capacity=780, extra_peak=900, cursor_extra=16)
        request = dict(policy="Meeting", projection="Cells", guard="combined", records=4194304)
        row = dict(schema="fiber-reach-v2", arm="joint-fibers", positions=True, defer=False,
                   retire=True, guard="combined", projection="Cells", policy="Meeting",
                   size=dict(total=64), selection=tests, search=search, mass=mass,
                   tables=dict(peak_bytes=700, peak_capacity_bytes=1400,
                               meeting_probes=counts["meetings"]),
                   fold=dict(charges, overflow_fallback=False))

        def check(test):
            return audit.verify_row(test, request, "joint", base, prices, "ok", 64)

        self.assertEqual(check(row)["credited"], 14)
        for part, field in [("fold", key) for key in row["fold"]] + [
                ("selection", "cells"), ("search", "peak_records"), ("search", "pairs")]:
            broken = deepcopy(row)
            broken[part][field] += 1
            with self.subTest(part=part, field=field), self.assertRaises(ValueError):
                check(broken)

    def test_physical_changes(self):
        control = dict(guard="selected", search=dict(alias_reads=8, pairs=9, peak_records=17),
                       tables=dict(peak_bytes=64, peak_capacity_bytes=128),
                       selection=dict(comparisons=6, cells=9))
        candidate = deepcopy(control)
        candidate.update(guard="combined", fold={})
        candidate["search"].update(pairs=7, peak_records=16)
        candidate["tables"].update(peak_bytes=48)
        self.assertEqual(audit.compare(control, candidate)["occupied"], 1)
        for group, field, bad in (("search", "alias_reads", 7), ("selection", "comparisons", 5),
                                  ("tables", "peak_capacity_bytes", 192)):
            test = deepcopy(candidate)
            test[group][field] = bad
            with self.assertRaises(ValueError):
                audit.compare(control, test)
        for arm in ("fold", "narrow"):
            candidate["guard"] = arm
            with self.assertRaises(ValueError):
                audit.compare(control, candidate)

    def test_overlap_probe_difference(self):
        base = dict(guard="selected", policy="Meeting", search=dict(peak_records=20, meetings=2),
                    selection=dict(comparisons=0), tables=dict(meeting_probes=40))
        test = deepcopy(base)
        test["guard"] = "fold"
        test["tables"]["meeting_probes"] += 18
        self.assertEqual(audit.compare(base, test)["more_probes"], 1)
        test["tables"]["meeting_probes"] += 1
        with self.assertRaises(ValueError):
            audit.compare(base, test)
