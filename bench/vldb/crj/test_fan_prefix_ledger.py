"""Check public counts, complete coverage and the separation of partial attempts."""
from copy import deepcopy
import json
from unittest import TestCase

from bench.vldb.crj.fan_prefix_ledger import RESULTS, summarize, validate


def load(name):
    return json.loads((RESULTS / (name + ".json")).read_bytes())


class Ledger(TestCase):
    def test_pinned_public_claims(self):
        profile = load("profile")
        for build, counts in (("depot1", (14, 1, 0)), ("depot2", (21, 11, 6)),
                              ("rescan1", (64, 38, 32))):
            table = validate(profile, build, load(build))
            self.assertEqual((table["ok"], table["memory_limit"], table["partial"]), counts)
            self.assertEqual((table["staged_lookups"], table["online_lookups"]), (3037703, 822))
        t = profile["totals"]
        self.assertEqual((t["packed"], t["run_packed"]), (17206840, 17301794))
        self.assertEqual((t["retained"], t["peak"]), (32 << 20, 38 << 20))

    def test_rescan_evidence(self):
        good = load("rescan1")
        for key in ("rescan_default", "rescan_bytes", "rescan_exceptions", "prefix_nodes", "tape_bytes"):
            ledger = deepcopy(good)
            row = next(r for r in ledger["runs"] if r["arm"] == "meeting:fan-rescan")
            row[key] = True if key == "rescan_default" else row[key] + 1
            with self.assertRaises(ValueError):
                validate(load("profile"), "rescan1", ledger)
        ledger = deepcopy(good)
        ledger["runs"].pop()
        with self.assertRaises(ValueError):
            validate(load("profile"), "rescan1", ledger)

    def test_corrupt_histogram(self):
        for key in ("tape_capacity", "nodes", "calls", "skipped", "wide", "paint"):
            profile = load("profile")
            profile["totals"][key] += 1
            with self.assertRaises(ValueError):
                summarize(profile)
        profile = load("profile")
        profile["widths"]["1"]["active"] += 1
        with self.assertRaises(ValueError):
            summarize(profile)

    def test_no_stale_or_incomplete_cells(self):
        pristine = load("depot2")
        for key, value in (("peak_bytes", 1 << 32), ("seeks", 0), ("tape_bytes", 1),
                           ("prefix_skipped", 0), ("typed", [0, ""]), ("ordered_sha256", "0"*64),
                           ("unredacted", "unexpected field")):
            ledger = deepcopy(pristine)
            ledger["runs"][1][key] = value
            with self.assertRaises(ValueError):
                validate(load("profile"), "depot2", ledger)
        for count in (1, -1):
            ledger = deepcopy(pristine)
            ledger["runs"] = ledger["runs"][:count]
            with self.assertRaises(ValueError):
                validate(load("profile"), "depot2", ledger)
        partial = next(row for row in pristine["runs"] if "partial" in row)
        partial["typed"] = pristine["runs"][0]["typed"]
        with self.assertRaises(ValueError):
            validate(load("profile"), "depot2", pristine)
