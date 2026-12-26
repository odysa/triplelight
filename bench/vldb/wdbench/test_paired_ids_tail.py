"""Offline IDs-tail selection tests with synthetic frames, no graph or full runs."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import gap_compare, test_paired_thermal as thermal
from audit_pack import ordered
import paired_cases as panels
import paired_runs

PANEL = "ids-tail"


def rows():
    keys = [c.key for c in ordered("full")]
    neutral = [k for k in keys if k not in panels.TAIL_KEYS][:1226]
    known = {key: [1, "1" * 64] for key in panels.TAIL_KEYS.union(neutral)}
    legs = []
    for policy in (False, True):
        leg = []
        for key in keys:
            if key not in known or (not policy and key in panels.BINDINGS):
                leg.append(dict(case=key, mode="ids", status="memory_limit", reference="incomplete"))
                continue
            difference = 10 if key in panels.IDS_TAIL["largest_6"] else -5 if key in panels.IDS_TAIL["smallest_4"] else 0
            leg.append(dict(case=key, mode="ids", status="ok", typed=known[key].copy(), reference="match",
                            ids_ns=100 + (difference if policy else 0), wall_ns=500))
        legs.append(leg)
    return legs[0], legs[1], keys, known


class Tail(unittest.TestCase):
    def test_published_selection_with_two_pinned_packs(self):
        a, p, keys, known = rows()
        expected = panels.check_tail(a, p, keys, known)
        self.assertEqual(expected["shared_matches"], 1236)
        self.assertEqual(set(expected["newly_verified"]), panels.BINDINGS)
        packs = {name: dict(panels.IDS_TAIL[name], samples=leg, source_revision=gap_compare.REVISIONS[name],
                            reference_sha256=panels.IDS_TAIL["reference_sha256"])
                 for name, leg in (("A", a), ("P", p))}
        with patch.object(gap_compare, "load", side_effect=packs.__getitem__), \
                patch.object(gap_compare.gap_provenance, "frozen", return_value=(known, {})):
            self.assertEqual(panels.verify_tail_packs("A", "P"), expected)
            with self.assertRaisesRegex(ValueError, "different IDs pack"):
                panels.verify_tail_packs("P", "A")
            packs["P"]["samples_sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "different IDs pack"):
                panels.verify_tail_packs("A", "P")
        with self.assertRaisesRegex(ValueError, "isolated V3"):
            panels.verify_ids_tail(None, None, b"changed")

    def test_ties_are_lexical_and_unverified_extremes_excluded(self):
        keys = [f"paths/{i}" for i in range(16, 0, -1)]
        answers = {k: [0, "2" * 64] for k in keys[1:]}
        a = [dict(case=k, mode="ids", status="ok", typed=[0, "2" * 64], wall_ns=1000, ids_ns=200,
                  reference="match" if k in answers else "unverified") for k in keys]
        p = [dict(row, ids_ns=900 if i == 0 else 210 if i < 10 else 190) for i, row in enumerate(a)]
        result = panels.derive_tail(a, p, keys, answers)
        self.assertEqual(result["largest_6"], sorted(keys[1:10])[:6])
        self.assertEqual(result["smallest_4"], sorted(keys[10:])[:4])
        self.assertEqual(result["newly_verified"], [])

    def test_cannot_drop_failures_change_clock_or_relabel_answers(self):
        a, p, keys, known = rows()
        with self.assertRaisesRegex(ValueError, "incomplete IDs"):
            panels.derive_tail(a, p[:-1], keys, known)
        target = next(row for row in p if row["case"] in panels.IDS_TAIL["largest_6"])
        for change in (dict(mode="http"), dict(ids_ns=True), dict(ids_ns=501), dict(typed=[1, "f" * 64]),
                       dict(reference="unverified"), dict(ids_ns=99)):
            with self.subTest(change=change), patch.dict(target, change), self.assertRaises(ValueError):
                panels.check_tail(a, p, keys, known)

    def test_subset_and_thermal_registration(self):
        with TemporaryDirectory() as folder:
            receipt = thermal.synthetic(Path(folder))[0]["receipt"]
        hashes = json.loads(Path(__file__).with_name("paired_cases").joinpath("ids-tail.json").read_bytes())["query_sha256"]
        receipt.update(panel=PANEL, case_list_sha256=panels.PINS[PANEL], query_sha256=hashes,
                       reference_sha256=panels.IDS_TAIL["reference_sha256"])
        thermal.audit.controls(receipt)
        with self.assertRaisesRegex(ValueError, "isolated V3"):
            thermal.audit.controls(dict(receipt, reference_sha256="0" * 64))
        frame = dict(mode="ids", status="ok", reference="unverified", start=1, wall_ns=10, ids_ns=9,
                     id_rows=0, bytes=10, typed=[0, "0" * 64], cgroup={})
        with self.assertRaisesRegex(ValueError, "missing V3 verdict"):
            paired_runs.check_attempt(receipt, frame)


if __name__ == "__main__":
    unittest.main()
