"""Adversarial checks for the closed primary and both independent follow-ups."""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from factor_compressed_trials import Request
from factor_diagnostic import encoded, write
from factor_hdt_capture import Selection
import factor_rematch as rematch
from factor_scope import digest
from test_factor_defer_verified import fixture


def sample():
    jobs = [Request(str(i).encode(), "native", 1, 1) for i in range(4)]
    old = {}
    for i, job in enumerate(jobs):
        for j, mode in enumerate(rematch.WITH_DEFER):
            old[job, mode] = dict(status="timeout") if j < (13, 0, 11, 1)[i] else fixture(mode)
    return jobs, old


def primary(root, final):
    jobs = [(digest(str(i).encode()), mode) for i in range(227) for mode in ("off", "wide")]
    release = dict(worker="a" * 40, attempts=454, schedule=digest(encoded(jobs)))
    write(root / "schedule.json", release)
    receipt = dict(worker=dict(revision=release["worker"], sha256="b" * 64),
                   source=dict(triples=rematch.TRIPLES, manifest=rematch.STORE))
    write(root / "complete.json", receipt)
    for i, (query, mode) in enumerate(jobs):
        status = "timeout" if i < 453 else final
        row = dict(query=query, mode=mode, reply=dict(status=status))
        if status == "timeout":
            folder = root / f"{i:03}"
            folder.mkdir()
            (folder / "trace").touch()
            row["shutdown"] = "complete"
        write(root / f"{i:03}.json", row)
    return digest(encoded(release))


class Rematch(unittest.TestCase):
    def test_select_by_timeout_keep_full_panels_and_failed_repeats(self):
        jobs, old = sample()
        selected = rematch.selection(jobs, old)
        self.assertEqual(selected, [jobs[0], jobs[2], jobs[3]])
        plan = rematch.registration(selected, old, {})
        self.assertEqual(plan["prior"], {"ok": 23, "timeout": 25})
        self.assertEqual(plan["attempts"], 48)
        self.assertEqual(plan["limits"], dict(rematch.LIMITS, timeout=10, scratch=rematch.SCRATCH,
                                              minimum_free=rematch.MIN_SPACE, stop_margin=rematch.GUARD))
        rows = {(j, m): fixture(m) for _, m, j in rematch.scheduled(selected)}
        self.assertEqual(Counter(m for _, m in rows), dict.fromkeys(rematch.WITH_DEFER, 3))
        refs = {j.query: dict(status="ok", count=4) for j in jobs}
        self.assertEqual(rematch.outcome(old, rows, refs), {"timeout_to_match": 25, "ok_to_identical": 23})
        rows[jobs[0], "direct/scalar"]["shutdown"] = "failed"
        rows[jobs[0], "defer/auto"] = dict(status="space")
        rows[jobs[3], "direct/scalar"] = dict(status="timeout")
        self.assertEqual(rematch.outcome(old, rows, refs),
                         {"timeout_to_match": 23, "timeout_to_unclean_shutdown": 1, "timeout_to_worker_timeout": 1,
                          "ok_to_identical": 22, "ok_to_incomplete": 1})
        with self.assertRaises(ValueError):
            rematch.selection([*jobs, jobs[0]], old)
        old[jobs[1], "direct/packed"] = dict(status="timeout")
        with self.assertRaises(ValueError):
            rematch.registration(rematch.selection(jobs, old), old, {})

    def test_no_reopening_after_partial_primary(self):
        jobs, old = sample()
        selected = rematch.selection(jobs, old)
        subset = [Selection(j.query, (), "blank") for j in selected]
        worker = dict(revision=rematch.REVISION, sha256="1" * 64)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, target = root / "primary", root / "supplement"
            source.mkdir()
            pin = primary(source, "space")
            with (patch.object(rematch, "PRIMARY", pin), patch.object(rematch, "release", return_value=worker),
                  patch.object(rematch.blank, "capture") as bags, patch.object(rematch, "collect") as scalar):
                rematch.capture(target, selected, {}, subset, {}, None, None, None, source)
                self.assertFalse(bags.called or scalar.called)
                previous = rematch.read(target / "sequence.json")["primary"]
                self.assertEqual(previous["attempted"], 453)
                for name, paths in (("timeout", (f"{i:03}" for i in range(48))), ("blank", range(3))):
                    archive = target / name
                    self.assertIsNone(rematch.read(archive / "complete.json")["source"])
                    for index in paths:
                        self.assertEqual(rematch.read(archive / f"{index}.json")["reply"], {"status": "space"})
                (source / "453.json").write_bytes((source / "452.json").read_bytes())
                with self.assertRaises(ValueError):
                    rematch.primary_closed(source)

    def test_closed_timed_out_primaries_are_attempts(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(rematch, "PRIMARY", primary(root, "timeout")):
                record = rematch.primary_closed(root)
                self.assertEqual(record["attempted"], 454)
                self.assertIsNone(record["blocked"])
                (root / "001/trace").unlink()
                with self.assertRaises(ValueError):
                    rematch.primary_closed(root)

    def test_published_prerequisites_and_denominators(self):
        root = rematch.RESULTS
        raw = root / "optional-rematch/schedule.json"
        plan = rematch.read(raw)
        self.assertEqual(digest(raw.read_bytes()), "c5cb2aff9e05a50150f032a4ffc09311ce6016db5e02533c02352cb6a4b04f5c")
        for key, suffix in (("primary", "wd-terminal-products/schedule.json"),
                            ("before", "optional-hdt-blank/report.json"),
                            ("first", "optional-defer-verified/report.json"),
                            ("blank", "optional-hdt-blank/schedule.json")):
            self.assertEqual(plan[key], digest((root / suffix).read_bytes()))
        self.assertEqual(plan["controls"], list(rematch.WITH_DEFER))
        self.assertEqual(plan["worker"], rematch.REVISION)
        self.assertEqual(plan["attempts"], 3 * len(plan["controls"]))
        self.assertEqual(plan["prior"], dict(ok=23, timeout=25))
