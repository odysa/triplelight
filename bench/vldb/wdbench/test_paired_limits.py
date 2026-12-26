"""Exercise the post-selected panel without a graph, subprocess or query text."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from audit_pack import ordered
import paired_cases as panels
import paired_metrics
import paired_runs
import paired_subset as runner
import paired_trace
from prepare import digest, manifest
from worker import Worker, worker_env

PANEL = "reference-limits"
PROOF = b"plan_trace strategy=disjoint-star patterns=4 in=1 out=0 us=3 | private step\n"


class Limits(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.binary = self.root / "MANIFEST"
        self.binary.write_bytes(b"test file")
        file = Path(__file__).with_name("paired_cases") / (PANEL + ".json")
        self.hashes = json.loads(file.read_bytes())["query_sha256"]

    def test_regenerate_from_pinned_inputs_keeps_empty_and_exactly_at_cap(self):
        hashes = dict(self.hashes, ignored="a" * 64, too_large="b" * 64, unknown="c" * 64)
        rows = [dict(case=k, mode="ids", status="timeout" if k == "ignored" else "memory_limit") for k in hashes]
        answers = {k: [0, "f" * 64] for k in hashes if k != "unknown"}
        answers["too_large"][0] = 100001
        answers["paths/128"][0] = 100000
        samples = b"".join(json.dumps(row).encode() + b"\n" for row in rows)
        coverage = panels.encoded(dict(all=dict(selected=len(rows))))
        ref = panels.encoded(dict(answers=answers, query_sha256=hashes))
        pins = dict(samples_sha256=digest(samples), coverage_sha256=digest(coverage), reference_sha256=digest(ref))
        with patch.dict(panels.SELECTION, pins):
            pin = digest(panels.encoded(panels.registration(PANEL, self.hashes)))
            with patch.dict(panels.PINS, {PANEL: pin}):
                panels.verify_limits(samples, coverage, ref)
                with self.assertRaisesRegex(ValueError, "post-selection"):
                    panels.verify_limits(samples, coverage, ref + b" ")

    def test_control_boundaries(self):
        for args in (["--closed", "domain"], ["--support", "bits", "--crj", "paired"],
                     ["--bridge", "scalar"], ["--path-factor", "compact"], ["--disjoint", "auto"],
                     ["--crj-select", "late"]):
            with self.subTest(args=args), redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                runner.main(self.argv("bad") + args)
        for key, value in (("support", "scalar"), ("bridge", "bits"), ("closed", "count"),
                           ("path-factor", "point"), ("disjoint", "1"), ("crj-select", "bound")):
            with self.subTest(key=key), redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                runner.main(self.argv("bad") + ["--crj", "meeting", "--crj-tape", "--" + key, value])
        self.assertFalse((self.root / "bad").exists())
        for change in (dict(path_factor="compact"), dict(crj_select="late"), dict(crj_support="bits"),
                       dict(crj_disjoint="auto"), dict(crj_tape="private-events-v1")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                paired_runs.strategy(dict(suite="subset", **change), False)
        with self.assertRaises(ValueError):
            paired_runs.strategy(dict(suite="full", path_factor="bag"), False)
        meta = dict(panel=PANEL, reference_sha256=panels.SELECTION["reference_sha256"],
                    reference_variant="derived-55-v1", cross_variant=False)
        with self.assertRaisesRegex(ValueError, "isolated V3"):
            panels.check_reference(meta)
        panels.check_reference(dict(meta, blank_node_check="isolated-v1"))
        with self.assertRaisesRegex(ValueError, "isolated V3"):
            panels.check_reference(dict(meta, blank_node_check="isolated-v1", cross_variant=True))
        complete = dict(mode="ids", status="ok", reference="unverified", start=1, wall_ns=10, ids_ns=5,
                        id_rows=0, bytes=20, typed=[0, "0" * 64])
        with self.assertRaisesRegex(ValueError, "missing V3 verdict"):
            paired_runs.check_attempt(dict(meta, max_rows=100000, max_bytes=32 << 20), complete)

    def argv(self, name):
        return [str(self.root), str(self.root), str(self.root / name), "--case-list", PANEL,
                "--ids", str(self.binary)]

    def collect(self, name, args):
        selected = [c for c in ordered("full") if c.key in self.hashes]
        source = manifest(selected, "subset")
        source["query_sha256"] = self.hashes
        real = runner.receipt
        environments = []

        def receipt(*args):
            return dict(real(*args), boot="77f42517-04bb-4368-bdf7-354f05a57752")

        def start(worker, *, stderr=None):
            worker.starts += 1
            worker.plan = stderr

        def ask(worker, query):
            if not worker.starts:
                worker.start()
            env = worker_env(worker.args)
            environments.append(env)
            if worker.plan and len(environments) == 1:
                os.write(worker.plan.fileno(), PROOF)
            return dict(status="memory_limit", start=1, wall_ns=10), None

        with patch.object(runner, "select", return_value=(PANEL, selected)), \
                patch.object(runner, "receipt", receipt), patch.object(runner, "manifest", return_value=source), \
                patch.object(Worker, "start", start), patch.object(Worker, "ask", ask), \
                patch.dict(os.environ, {"TL_FACTOR_PATH": "bad", "TL_CRJ_SELECT": "bad", "TL_CRJ_BRIDGE": "bad"}), \
                redirect_stdout(StringIO()):
            self.assertEqual(runner.main(self.argv(name) + args), 0)
        self.assertEqual(len(environments), 11)
        return self.root / name, environments[0]

    def test_requested_controls_bind_timing_and_do_not_escape_to_the_baseline(self):
        plain, initial = self.collect("stock", ["--timing"])
        self.assertFalse(any(k.startswith(("TL_CRJ", "TL_FACTOR_")) for k in initial))
        out, env = self.collect("test", ["--timing", "--crj", "auto", "--support", "bits", "--closed", "components",
                                         "--bridge", "scalar", "--path-factor", "both", "--crj-select", "bound",
                                         "--disjoint", "1"])
        controls = dict(crj_support="bits", crj_closed="components", crj_bridge="scalar",
                        path_factor="both", crj_select="bound")
        self.assertEqual({k: v for k, v in env.items() if k.startswith(("TL_CRJ", "TL_FACTOR_"))},
                         dict(TL_CRJ="auto", TL_CRJ_SUPPORT="bits", TL_CRJ_CLOSED="components", TL_CRJ_BRIDGE="scalar",
                              TL_FACTOR_PATH="both", TL_CRJ_SELECT="bound", TL_CRJ_DISJOINT="1"))
        self.assertNotIn("TRIPLELIGHT_TRACE_PLAN", env)
        report = paired_metrics.analyze([("A", plain), ("P", out)])
        self.assertEqual(report["runs"]["P/ids"]["inputs"]["strategy"],
                         dict(controls, crj="auto", crj_disjoint="1"))
        file = out / "summary.json"
        summary = json.loads(file.read_bytes())
        self.assertEqual(summary["requested_modifiers"], controls)
        summary["requested_modifiers"]["crj_support"] = "scalar"
        file.write_bytes(panels.encoded(summary))
        with self.assertRaisesRegex(ValueError, "unbound subset modifiers"):
            list(paired_runs.load(out))

    def test_legacy_star_proof_and_independent_unary_flags(self):
        out, env = self.collect("star", ["--disjoint", "1", "--crj-select", "bound", "--path-factor", "point"])
        self.assertNotIn("TL_CRJ", env)
        self.assertNotIn("TL_PHYSICAL", env)
        self.assertNotIn("TL_CRJ_BRIDGE", env)
        self.assertEqual(env["TL_FACTOR_PATH"], "point")
        self.assertEqual(env["TL_CRJ_SELECT"], "bound")
        raw = (out / "samples.jsonl").read_bytes()
        self.assertNotIn(b"private step", raw)
        rows = list(map(json.loads, raw.splitlines()))
        self.assertEqual(rows[0]["case"], "multiple_bgps/171")
        self.assertEqual(rows[0]["trace"]["plans"], {"disjoint-star": 1})
        self.assertEqual(rows[0]["trace"]["physical"], [
            dict(axis="disjoint", mode="1", outcome="empty_star", counters=dict(out=0))])
        self.assertTrue(all(row["trace"]["physical"] == [] for row in rows[1:]))
        wrong = paired_trace.project(PROOF, b"", "baseline", None, {"disjoint": "loop"})
        self.assertEqual(wrong["error"], "policy_conflict")
        with self.assertRaisesRegex(ValueError, "nonempty"):
            paired_trace.project(PROOF.replace(b"out=0", b"out=1"), b"", "baseline", None, {"disjoint": "1"})
