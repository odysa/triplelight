"""Exercise the guard-only collector with synthetic SELECT frames and no worker processes."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import paired_cases
import paired_guards
import paired_subset
import paired_trace
from prepare import Case
from worker import Worker, worker_env

PANEL = "reference-limits"
COMBINED = "star-loop-guards"
STAR = b"plan_trace strategy=disjoint-star patterns=4 in=1 out=0 us=1 | private step\n"
LOOP = (b"plan_trace strategy=disjoint-loop-guards patterns=3 in=1 out=0 us=2 loop_counts=1 loop_rows=7 "
        b"loop_examined=3 loop_hits=1 loop_loaded=7 loop_skipped=0 loop_seeks=1 loop_bytes=98328 "
        b"loop_outcome=NoSuccessor | private step\n")
FRAME = b'{"head":{"vars":[]},"results":{"bindings":[]}}'


class Guards(unittest.TestCase):
    def test_only_report_the_actual_proof(self):
        def project(plan, control):
            return paired_trace.project(plan, b"", "baseline", None, {"disjoint": control})

        for plan, mode, conflict in ((STAR, "1", "loop-guards"), (LOOP, "loop-guards", "1")):
            observed = project(plan, COMBINED)
            self.assertIsNone(observed["error"])
            self.assertEqual(observed, project(plan, mode))
            self.assertEqual(observed["physical"][0]["mode"], mode)
            self.assertEqual(project(plan, conflict)["error"], "policy_conflict")
        self.assertEqual(project(b"", COMBINED)["physical"], [])
        bare = LOOP.replace(b"disjoint-loop-guards", b"disjoint-loop")
        self.assertEqual(project(bare, COMBINED)["error"], "policy_conflict")
        for invalid in (LOOP.replace(b"NoSuccessor", b"Candidate"), LOOP.replace(b"out=0", b"out=1"),
                        LOOP.replace(b"NoSuccessor", b"Exhausted"), LOOP.replace(b"seeks=1", b"seeks=0"),
                        STAR.replace(b"out=0", b"out=1"), STAR.replace(b"star", b"future")):
            with self.assertRaises(ValueError):
                project(invalid, COMBINED)

    def test_dedicated_cli_only(self):
        base = [".", ".", "out", "--ids", "worker", "--case-list", PANEL, "--isolated-bnodes",
                "--reference", "ref", "--disjoint", COMBINED]
        for fn, flags in ((paired_subset.main, []), (paired_guards.main, []),
                          (paired_guards.main, ["--trace-plan", "--timing"]),
                          (paired_guards.main, ["--trace-plan", "--crj-tape"]),
                          (paired_guards.main, ["--trace-plan", "--case-list", "crj"])):
            with patch.object(paired_subset, "execute") as execute, redirect_stderr(StringIO()), \
                    self.assertRaises(SystemExit):
                fn(base + flags)
            execute.assert_not_called()

    def test_cross_mode_capture_and_controls(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            binary = root / "MANIFEST"
            binary.write_bytes(b"fixture")
            selected = [Case("multiple_bgps", i, b"private") for i in (171, 139, 1)]

            def reference(_, data):
                data.update(reference_sha256=paired_cases.SELECTION["reference_sha256"],
                            reference_variant="derived-55-v1", cross_variant=False)
                return {c.key: paired_subset.run.canonical(FRAME, False) for c in selected}

            for mode in (None, "1", "loop-guards", COMBINED):
                output = root / (mode or "baseline")
                args = [folder, folder, str(output), "--case-list", PANEL, "--trace-plan",
                        "--ids", str(binary), "--http", str(binary), "--reference", "fixture", "--isolated-bnodes",
                        "--chain", "paid-pivots", "--product", "anchors", "--sip", "auto", "--anchor", "frontier",
                        "--crj", "meeting", "--support", "bits", "--bridge", "bits", "--closed", "components",
                        "--path-factor", "both"]
                if mode:
                    args.extend(["--disjoint", mode])
                proofs = [STAR if mode in ("1", COMBINED) else b"", LOOP if mode in ("loop-guards", COMBINED) else b""]
                envs = {}

                def start(worker, *, stderr=None):
                    worker.starts += 1
                    worker.plan = stderr
                    worker.index = 0
                    envs[worker.mode] = worker_env(worker.args)

                def ask(worker, query):
                    if not worker.starts:
                        worker.start()
                    i = worker.index
                    worker.index += 1
                    if i == 2:
                        return dict(status="memory_limit", start=1, wall_ns=7), None
                    os.write(worker.plan.fileno(), proofs[i])
                    row = dict(status="ok", start=1, wall_ns=5, **{worker.mode + "_ns": 3})
                    if worker.mode == "ids":
                        row["id_rows"] = 0
                    return row, FRAME

                with patch.object(paired_subset, "select", return_value=(PANEL, selected)), \
                        patch.object(paired_subset.run, "reference", reference), \
                        patch.object(Worker, "start", start), patch.object(Worker, "ask", ask), \
                        patch.dict(os.environ, {"TL_CRJ_DISJOINT": "stale", "TL_CRJ_SELECT": "bound",
                                                "TL_CRJ_TRACE": "stale"}), redirect_stdout(StringIO()):
                    self.assertEqual(paired_guards.main(args), 0)
                raw = (output / "samples.jsonl").read_bytes()
                self.assertNotIn(b"private", raw)
                rows = [json.loads(line) for line in raw.splitlines()]
                receipt = json.loads((output / "receipt.json").read_bytes())
                summary = json.loads((output / "summary.json").read_bytes())
                self.assertEqual(receipt["format"], "wdbench-guards-v1")
                self.assertEqual(receipt.get("crj_disjoint"), mode)
                self.assertEqual(summary.get("requested_disjoint"), mode)
                self.assertEqual(receipt["phase"], "diagnostic")
                self.assertEqual(receipt["physical"], dict(chain="paid-pivots", product="anchors", sip="auto"))
                self.assertFalse(any(row.keys() & {"ids_ns", "http_ns", "wall_ns"} for row in rows))
                self.assertEqual([row["reference"] for row in rows], ["match", "match", "incomplete"] * 2)
                self.assertEqual([row["cross_mode"] for row in rows[3:]], ["agree", "agree", "incomplete"])
                self.assertEqual(list(envs), ["http", "ids"])
                for api, env in envs.items():
                    self.assertEqual(env.get("TL_CRJ_DISJOINT"), mode)
                    self.assertNotIn("TL_CRJ_SELECT", env)
                    self.assertNotIn("TL_CRJ_TRACE", env)
                    self.assertEqual(env["TRIPLELIGHT_TRACE_PLAN"], "1")
                    self.assertEqual(env["TL_PHYSICAL"], "chain=paid-pivots,product=anchors,sip=auto")
                    self.assertEqual(env["TL_CRJ_ANCHOR"], "frontier")
                    self.assertEqual(env["TL_FACTOR_PATH"], "both")
                    self.assertEqual([env["TL_CRJ_" + k] for k in ("SUPPORT", "BRIDGE", "CLOSED")],
                                     ["bits", "bits", "components"])
                    data = summary["modes"][api]["all"]
                    self.assertEqual(data["statuses"], {"ok": 2, "memory_limit": 1})
                    if mode == COMBINED:
                        self.assertEqual(data["physical"]["disjoint"]["modes"], {"1": 1, "loop-guards": 1})
                        self.assertEqual(data["physical"]["disjoint"]["counters"]["loop_seeks"], 1)
