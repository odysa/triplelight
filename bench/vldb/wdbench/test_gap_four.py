"""Tiny W1 schedules. Keep the real binding, pairwise checks and native estimators."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from . import gap_four as audit, gap_provenance
from audit_pack import LIMITS, encoded, parse
from prepare import digest
import run

# A IDs, P IDs, P HTTP, A HTTP. Times are deliberately unrelated across interfaces.
CASES = {
    "paths/7": (100, 80, 700, 600),
    "paths/2": (5, 10, 90, 140),
    "paths/11": (12, 12, 17, 17),
    "paths/1": (1, 1000, "memory_limit", 35),  # IDs-only pair, HTTP loses
    "paths/4": ("timeout", 7, 3, 4),          # HTTP-only pair, IDs gains
    "paths/8": (8, 8, 8, 8),                 # unanimous, no independent answer
    "paths/5": ("memory_limit", "oversized_rows", "oversized_rows", "timeout"),
}


def row(key, mode, value):
    item = dict(case=key, mode=mode, start=1, wall_ns=1001, reference="incomplete")
    if isinstance(value, int):
        item.update(status="ok", reference="unverified" if key == "paths/8" else "match",
                    typed=[1, digest(key.encode())], bytes=80)
        item[mode + "_ns"] = value
        if mode == "ids":
            item["id_rows"] = 1
    else:
        item["status"] = value
        if value == "oversized_rows":
            item["id_rows" if mode == "ids" else "observed_rows"] = LIMITS["max_rows"] + 1
    return item


def archive(index, slot):
    arm, mode = slot.split("-")
    binaries = {name: digest((arm + name).encode()) for name in gap_provenance.WORKERS.values()}
    config = dict(LIMITS, boot_sha256="a"*64, timestamp=f"2026-12-20T12:0{index}:00Z",
                  query_manifest_sha256="1"*64, manifest_sha256="2"*64,
                  blank_node_check=run.ISOLATED_BNODES, binaries={mode: binaries[gap_provenance.WORKERS[mode]]})
    if arm == "P":
        config.update(audit.primary.TREATMENT, dispatch_log=False)
    proof = dict(store={}, importer_revision="b"*40, binaries=dict(binaries, **{"triplelight-import-hdt": "c"*64}))
    samples = [row(k, mode, v[index]) for k, v in CASES.items()]
    summary = dict(count_only={}, count_disputes=[], wrong_cases=[], invalid_cases=[], blank_conflicts=[])
    return dict(config=config, source_revision=audit.primary.REVISIONS[arm], reference_sha256=audit.primary.V3,
                provenance=proof, samples=samples, summary=dict(modes={mode: summary}, issues=[]), workers=None,
                archive_sha256=digest(slot.encode()), samples_sha256=digest(encoded(samples)), receipt_sha256="d"*64)


class Four(unittest.TestCase):
    def setUp(self):
        self.packs = {slot: archive(i, slot) for i, slot in enumerate(audit.primary.ORDER)}
        cohorts = dict(ordinary_v2=set(CASES)-{"paths/8"}, isolated_v2_extra=set(), isolated_v3_extra=set(),
                       no_reference={"paths/8"})
        for name, value in (("ordered", [SimpleNamespace(key=k) for k in CASES]), ("references", (cohorts, set()))):
            mocked = patch.object(audit.primary, name, return_value=value)
            mocked.start()
            self.addCleanup(mocked.stop)

    def test_nonpooled_intersection_and_directions(self):
        report = audit.compare(self.packs, "e"*64)
        self.assertTrue(report["clean"])
        self.assertEqual(report["common_ids"], ["paths/7", "paths/2", "paths/11"])
        ids, http = report["modes"]["ids"], report["modes"]["http"]
        self.assertEqual(ids["pair_verified"]["retained"], 4)
        self.assertEqual(ids["pair_verified"]["gained_ids"], ["paths/4"])
        self.assertEqual(http["pair_verified"]["lost_ids"], ["paths/1"])
        self.assertEqual(ids["p_minus_a_ns"], [-20, 5, 0])
        self.assertEqual(http["p_minus_a_ns"], [100, -50, 0])
        self.assertEqual(ids["P"], dict(n=3, total=102, p50=12, p95=80, p99=80))
        self.assertEqual(http["signed_ns"], dict(n=3, total=50, p50=0, p95=100, p99=100))
        self.assertEqual(ids["right_over_1_5x"], [["paths/2", 5, 10]])
        self.assertEqual((http["gains_ns"]["total"], http["losses_ns"]["total"], http["ties"]), (-50, 100, 1))
        self.assertEqual(report["slots"]["A-ids"]["blocked"], {"timeout": 1})
        self.assertEqual(report["slots"]["P-http"]["limits"], {"memory_limit": 1, "oversized_rows": 1})
        self.assertEqual(report["slots"]["P-ids"]["verified_outside_common"], 2)

    def test_preserve_wrong_answer_and_empty_intersection(self):
        for item in self.packs["P-ids"]["samples"][:3]:
            item.update(reference="mismatch", typed=[1, digest(b"wrong")])
        report = audit.compare(self.packs, "e"*64)
        self.assertFalse(report["clean"])
        self.assertEqual(report["common_ids"], [])
        self.assertEqual(report["slots"]["P-ids"]["mismatch"], 3)
        self.assertIsNone(report["modes"]["http"]["P"]["p99"])

    def test_reject_mixed_boot_reordered_rows_and_wrong_clock(self):
        arm = self.packs["P-http"]
        with patch.dict(arm["config"], boot_sha256="b"*64), self.assertRaisesRegex(ValueError, "boot"):
            audit.compare(self.packs, "e"*64)
        with patch.dict(arm, samples=arm["samples"][::-1]), self.assertRaisesRegex(ValueError, "assignments"):
            audit.compare(self.packs, "e"*64)
        with patch.dict(arm["samples"][0], ids_ns=1), self.assertRaisesRegex(ValueError, "native clock"):
            audit.compare(self.packs, "e"*64)

    def test_required_roster_and_exact_summary_pin(self):
        with TemporaryDirectory() as name, redirect_stdout(StringIO()):
            roster, target = Path(name)/"roster", Path(name)/"output"
            roster.write_bytes(b"changed")
            args = [*audit.primary.ORDER, "--roster", str(roster), "--roster-sha256", "e"*64]
            with self.assertRaisesRegex(ValueError, "roster digest"):
                audit.main([*args, "--output", str(target)])
            with patch.object(audit.gap_roster, "locked", return_value=self.packs):
                with self.assertRaisesRegex(ValueError, "primary paired"):
                    audit.main([*args, "--output", str(target), "--paired-sha256", "f"*64])
                self.assertEqual(audit.main([*args, "--output", str(target)]), 0)
                raw = target.read_bytes()
                replay = [*args, "--check", str(target), "--paired-sha256", parse(raw)["paired_report_sha256"]]
                self.assertEqual(audit.main([*replay, "--sha256", digest(raw)]), 0)
                with self.assertRaisesRegex(ValueError, "four-way report"):
                    audit.main([*replay, "--sha256", "0"*64])


if __name__ == "__main__":
    unittest.main()
