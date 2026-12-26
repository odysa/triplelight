"""Dry structural replay using public labels and synthetic outcomes for the full ID order."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import gap_shapes as shapes
from audit_pack import ordered, parse
from prepare import digest


def fixture(keys):
    # Rows follow A-ids, P-ids, P-http, A-http. The two pairs move in opposite directions.
    cells = {
        "c2rpqs/170": ("memory_limit", "match", "timeout", "match"),
        "c2rpqs/234": ("match", "mismatch", "match", "client_timeout"),
        "paths/521": ("oversized_rows", "unverified", "unverified", "oversized_bytes"),
        "single_bgps/100": ("worker_oom", "worker_oom", "worker_oom", "worker_oom"),
    }
    packs = {}
    for index, name in enumerate(shapes.primary.ORDER):
        samples = []
        for key in keys:
            result = cells[key][index] if key in cells else "timeout"
            if result in ("match", "mismatch", "unverified"):
                typed = [2, digest(b"wrong" if result == "mismatch" else b"same")]
                samples.append(dict(case=key, status="ok", reference=result, typed=typed))
            else:
                samples.append(dict(case=key, status=result))
        mode = dict(count_only={}, count_disputes=[], wrong_cases=[], invalid_cases=[], blank_conflicts=[])
        packs[name] = dict(samples=samples, archive_sha256="", receipt_sha256="", samples_sha256="",
                           summary=dict(modes={name.split("-")[1]: mode}, issues=[]))
    return packs


class ShapeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys = [c.key for c in ordered("full")]
        cls.packs = fixture(cls.keys)
        known = {"c2rpqs/170", "c2rpqs/234"}
        cohorts = dict(ordinary_v2=known, isolated_v2_extra=set(), isolated_v3_extra=set(),
                       no_reference=set(cls.keys) - known)
        # Keep the actual pair, outcome and disagreement logic. No archive or graph is opened.
        with patch.object(shapes.primary, "bind", return_value={}), \
                patch.object(shapes.primary, "references", return_value=(cohorts, set())):
            cls.base = shapes.primary.compare(cls.packs)
        with patch.object(shapes.primary, "compare", return_value=cls.base):
            cls.report = shapes.compare(cls.packs, "d" * 64)

    def test_cases_and_written_sites_have_distinct_denominators(self):
        tables = self.report["tables"]
        self.assertEqual(tables["all"]["cases"], 2658)
        self.assertEqual(sum(group["cases"] for group in tables["families"].values()), 2658)
        for family, cases, sites in (("paths", 660, 660), ("c2rpqs", 539, 648)):
            for partition in tables[family]["partitions"].values():
                self.assertEqual(sum(group["cases"] for group in partition.values()), cases)
                for group in partition.values():
                    counts = zip(*group["statuses"].values(), strict=True)
                    self.assertEqual([sum(v) for v in counts], [group["cases"]] * 4)
            for panel in tables[family]["overlapping"].values():
                self.assertEqual(sum(group["sites"] for group in panel.values()), sites)
        screens = tables["overlapping"]
        self.assertEqual(len(screens["shape"]), 73)
        tree = screens["shape"]["p/q*"]
        self.assertEqual((tree["cases"], tree["sites"]), (447, 463))
        self.assertEqual(screens["shape_demand"]["p/q* single_bound"]["sites"], 298)
        self.assertEqual(screens["shape_demand"]["p/q* dual_bound"]["sites"], 161)
        self.assertEqual(screens["demand"]["dual_bound"]["sites"], 468)
        self.assertEqual(screens["demand"]["single_bound"]["sites"], 765)
        self.assertEqual(screens["prefix_product"]["cases"], 13)
        self.assertEqual(screens["anchor_product"]["cases"], 8)
        self.assertEqual(screens["factorized_union"]["cases"], 21)
        self.assertEqual(screens["reverse_star"]["cases"], 182)
        self.assertEqual(screens["forced_reverse_star"]["cases"], 10)
        self.assertEqual(screens["historical_crj"]["cases"], 10)

    def test_direction_changes_and_conflicts(self):
        tables = self.report["tables"]
        self.assertFalse(self.report["clean"])
        changed = self.report["changes_or_conflicts"]
        self.assertEqual(set(changed), {"paths/521", "c2rpqs/170", "c2rpqs/234"})
        anchor = changed["c2rpqs/170"]
        self.assertEqual(anchor["demand"], "dual_bound,single_bound")
        self.assertEqual(anchor["written"], "p/q*,p/q*")
        self.assertEqual({s["demand"] for s in anchor["written_sites"]}, {"dual_bound", "single_bound"})
        self.assertEqual(anchor["statuses"], ["memory_limit", "match", "timeout", "match"])
        self.assertEqual(tables["overlapping"]["anchor_product"]["ids"], [1, 0, 1, 0])
        self.assertEqual(tables["overlapping"]["anchor_product"]["http"], [0, 1, 0, 1])
        self.assertEqual(tables["overlapping"]["historical_crj"]["ids"], [0, 1, 0, 0])
        self.assertEqual(tables["overlapping"]["reverse_star"]["http"], [0, 0, 1, 0])
        self.assertEqual(tables["all"]["statuses"]["worker_oom"], [1] * 4)
        self.assertEqual(tables["all"]["statuses"]["client_timeout"], [0, 0, 0, 1])
        self.assertTrue(changed["c2rpqs/234"]["answer_conflict"])
        self.assertEqual(changed["c2rpqs/234"]["lowered"], "star/both")
        self.assertEqual(changed["c2rpqs/234"]["written"], "p/q*")

    def test_changed_labels_missing_failure_and_swapped_deltas_rejected(self):
        with patch.object(shapes, "STATIC", "0" * 64), self.assertRaisesRegex(ValueError, "structural labels"):
            shapes.inventory()
        with patch.dict(shapes.paired_cases.PINS, crj="0" * 64), self.assertRaisesRegex(ValueError, "structural"):
            shapes.inventory()
        leg = self.packs["P-http"]
        rows = [row for row in leg["samples"] if row["case"] != "single_bgps/100"]
        with patch.dict(leg, samples=rows), self.assertRaisesRegex(ValueError, "assignments"):
            shapes.outcomes(self.packs, self.base, self.keys)
        pair = self.base["pairs"]["A-ids/P-ids"]
        with patch.dict(pair, gained_matches=pair["lost_matches"]), self.assertRaisesRegex(ValueError, "transitions"):
            shapes.outcomes(self.packs, self.base, self.keys)

    def test_cli_needs_external_lock_and_replays_exact_bytes(self):
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            roster, out = Path(folder) / "roster", Path(folder) / "out"
            roster.write_bytes(b"mock")
            args = ["a", "b", "c", "d", "--roster", str(roster), "--roster-sha256", "d" * 64]
            with self.assertRaisesRegex(ValueError, "roster digest"):
                shapes.main(args + ["--output", str(out)])
            self.assertFalse(out.exists())
            with patch.object(shapes.gap_roster, "locked", return_value=self.packs), \
                    patch.object(shapes.primary, "compare", return_value=self.base):
                self.assertEqual(shapes.main(args + ["--output", str(out)]), 1)
                self.assertEqual(parse(out.read_bytes()), self.report)
                check = args + ["--check", str(out), "--sha256", digest(out.read_bytes())]
                self.assertEqual(shapes.main(check), 1)
                out.write_bytes(out.read_bytes() + b" ")
                with self.assertRaisesRegex(ValueError, "different shape report"):
                    shapes.main(check)


if __name__ == "__main__":
    unittest.main()
