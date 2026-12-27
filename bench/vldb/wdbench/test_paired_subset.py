"""Small synthetic worker tests. Never invoke an engine or load a graph."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
import unittest
from unittest.mock import patch

from audit_pack import ordered
from dispatch import COUNTERS, PLATEAUS
import paired_cases as panels
import paired_metrics
import paired_subset as runner
import paired_trace
from prepare import digest
from worker import Worker, worker_env

SOURCE = os.getenv("WDBENCH")
ROOT = Path(__file__).with_name("paired_cases")
EARLY = "pauses=1 resumes=0 discarded=2"
FRONTIER = "frontier_nodes=5 frontier_arcs=2 frontier_visits=10"


def marker(extra="", outcome="accepted", out=1):
    return (f"plan_trace strategy=anchor-reuse patterns=1 in=1 out={out} us=17 stopped=nodes "
            f"seeds=4 pending=2 slots=64 {extra} outcome={outcome} scanned=1 proof_steps=6 staged=1\n").encode()


def event(edges=7, ns=5):
    data = dict(dict.fromkeys(COUNTERS, 0), v=1, strategy="meeting", eligible=True, fallback=False,
                reason="eligible", plus=True, inverse=False, edges=edges, seeks=3, scheduler_ns=ns)
    return json.dumps(data).encode() + b"\n"


class Subset(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_authenticate_ordered_ledgers_before_reading_queries(self):
        ids = {}
        for name, pin in panels.PINS.items():
            raw = (ROOT / (name + ".json")).read_bytes()
            self.assertEqual(digest(raw), pin)
            queries = json.loads(raw)["query_sha256"]
            panels.validate(name, queries)
            ids[name] = set(queries)
            changed = dict(reversed(queries.items())) if len(queries) > 1 else {}
            with self.assertRaises(ValueError):
                panels.validate(name, changed)
        self.assertEqual([len(ids[k]) for k in ("anchors", "anchors-forced", "crj")], [182, 10, 10])
        self.assertLess(ids["anchors-forced"], ids["anchors"])
        self.assertEqual(ids["bindings"], {"c2rpqs/462", "c2rpqs/176", "paths/128"})
        self.assertEqual(ids["memory"], {"multiple_bgps/139"})
        self.assertEqual(ids["reference-limits"], panels.REFERENCE_LIMITS)
        self.assertEqual(len(ids["reference-limits"]), 11)
        self.assertEqual(ids["ids-tail"], panels.TAIL_KEYS)
        self.assertEqual(len(ids["ids-tail"]), 13)
        self.assertLess(ids["bindings"] | ids["memory"], ids["reference-limits"])
        altered = self.root / "wrong.json"
        altered.write_bytes(raw + b" ")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            panels.select(self.root, str(altered))

    @unittest.skipUnless(SOURCE, "set WDBENCH to the pinned query checkout")
    def test_pinned_query_sources(self):
        for name in panels.PINS:
            for case_list in (name, str(ROOT / (name + ".json"))):
                panel, selected = panels.select(Path(SOURCE), case_list)
                self.assertEqual(panel, name)
                self.assertEqual(len(selected), {"anchors": 182, "bindings": 3, "memory": 1,
                                                 "reference-limits": 11, "ids-tail": 13}.get(panel, 10))

    def test_observation_requires_a_marker_and_disambiguates_common_preflight(self):
        plan = b"plan_trace strategy=path-scan in=1 out=1 us=33 | #0[private query text]\n"
        base = paired_trace.project(plan, b"", "early", None)
        self.assertEqual(base["handoffs"], [])
        self.assertNotIn("private", json.dumps(base))
        for arm, notes in (("early", EARLY), ("frontier", FRONTIER), ("resume", "")):
            row = paired_trace.project(plan + marker(notes), b"", arm, None)
            self.assertEqual(row["handoffs"][0]["observed"], arm)
            self.assertIsNone(row["error"])
            self.assertEqual(paired_trace.project(marker(notes), b"", "baseline", None)["error"], "policy_conflict")
        self.assertEqual(paired_trace.handoff(marker("", "budget", 0))["observed"], "preflight")
        with self.assertRaises(ValueError):
            paired_trace.handoff(marker(EARLY + " " + FRONTIER))
        with self.assertRaises(ValueError):
            paired_trace.handoff(marker(EARLY, "nodes", 1))

    def test_signature_excludes_times_and_raw_queries(self):
        a = paired_trace.project(marker(), event(), "resume", "meeting")
        b = paired_trace.project(marker().replace(b"us=17", b"us=44"), event(ns=99), "resume", "meeting")
        self.assertEqual(a, b)
        c = paired_trace.project(marker(), event(edges=8), "resume", "meeting")
        self.assertNotEqual(a["signature_sha256"], c["signature_sha256"])
        self.assertEqual(a["batches"][0]["edges"], 7)

    def test_calibrated_ledger_is_complete_and_times_do_not_change_signature(self):
        record = dict(json.loads(event()), events=9, rounds=7, ties=2, free_rounds=1,
                      counts=0, items=6, edge_items=5, reused=3, reused_edges=2, sources=2,
                      targets=1, bid_cells=7, bid_bytes=512, peak_bytes=900, probe_ns=8)

        def capture(**changes):
            batch = dict(record, **changes)
            return paired_trace.project(b"", (json.dumps(batch) + "\n").encode(), "baseline", record["strategy"])

        for strategy in runner.CALIBRATED:
            self.assertIn(strategy, runner.CRJ)
            record["strategy"] = strategy
            result = capture()
            self.assertEqual(result["batches"][0]["items"], 6)
            self.assertEqual(result["batches"][0]["scheduler_ns"], 5)
            self.assertEqual(result["signature_sha256"], capture(scheduler_ns=9)["signature_sha256"])
            for field, value in (("ties", 3), ("free_rounds", True), ("items", 3), ("bid_cells", 10),
                                 ("bid_bytes", 901), ("probe_ns", -1), ("edge_items", 6), ("fallback", True)):
                with self.assertRaises(ValueError):
                    capture(**{field: value})
        with self.assertRaises(ValueError):
            capture(reason="capacity", fallback=True)
        for field in ("ties", "free_rounds", "bid_cells", "bid_bytes"):
            del record[field]
        self.assertTrue(capture(reason="capacity", fallback=True)["batches"][0]["fallback"])
        with self.assertRaises(ValueError):
            capture()

    def test_concave_clock_is_complete_and_bounded(self):
        record = dict(json.loads(event()), events=9, rounds=7, ties=2, free_rounds=1,
                      counts=0, items=6, edge_items=5, reused=3, reused_edges=2, sources=2,
                      targets=1, bid_cells=7, bid_bytes=512, peak_bytes=900, probe_ns=8,
                      bid_steps=12, bid_ticks=123400, bid_activations=2)

        def capture(**changes):
            batch = dict(record, **changes)
            raw = (json.dumps(batch) + "\n").encode()
            return paired_trace.project(b"", raw, "baseline", batch["strategy"])

        self.assertEqual(runner.CONCAVE, ("concave-paired", "concave-meeting"))
        for strategy in runner.CONCAVE:
            self.assertIn(strategy, runner.CRJ)
            record["strategy"] = strategy
            result = capture()
            self.assertEqual(result["batches"][0]["bid_activations"], 2)
            signature = result["signature_sha256"]
            self.assertEqual(signature, capture(probe_ns=3)["signature_sha256"])
            self.assertNotEqual(signature, capture(bid_ticks=123401)["signature_sha256"])
            for field, value in (("bid_ticks", 5), ("bid_ticks", 6*65536+1),
                                 ("bid_steps", 6), ("bid_steps", 17),
                                 ("bid_activations", 8), ("bid_steps", True)):
                with self.assertRaises(ValueError):
                    capture(**{field: value})
            for field in ("bid_ticks", "bid_steps", "bid_activations"):
                saved = record.pop(field)
                with self.assertRaises(ValueError):
                    capture()
                record[field] = saved
            with self.assertRaises(ValueError):
                capture(strategy="endpoint-meeting")

        capped = dict(bid_saturations=2, bid_saturated_first=1, bid_saturated_deliveries=3,
                      bid_untouched=0, bid_excess=0)
        with self.assertRaises(ValueError):
            capture(**capped)
        self.assertEqual(len(set(PLATEAUS)), 6)
        for strategy in PLATEAUS:
            self.assertIn(strategy, runner.CRJ)
            record["strategy"] = strategy
            signature = capture(**capped)["signature_sha256"]
            self.assertNotEqual(signature, capture(**dict(capped, bid_saturated_first=2))["signature_sha256"])
            for field in capped:
                with self.assertRaises(ValueError):
                    capture(**{k: v for k, v in capped.items() if k != field})
                with self.assertRaises(ValueError):
                    capture(**dict(capped, **{field: True}))
            # Both possible heads at n=2 have to invest before the price is flat.
            with self.assertRaises(ValueError):
                capture(**dict(capped, bid_untouched=1))
            with self.assertRaises(ValueError):
                capture(**capped, free_rounds=0)
            for invalid in (dict(bid_saturations=3), dict(bid_saturated_first=3), dict(bid_excess=1),
                            dict(bid_saturations=0, bid_saturated_first=0, bid_saturated_deliveries=2),
                            dict(bid_saturated_deliveries=5), dict(bid_untouched=3),
                            dict(bid_saturated_deliveries=1, bid_untouched=0)):
                with self.assertRaises(ValueError):
                    capture(**dict(capped, **invalid))

        for reason in ("clock_limit", "clock_overflow", "clock_invariant"):
            with self.assertRaises(ValueError):
                capture(reason=reason, fallback=True)
        for field in ("bid_activations", "bid_ticks", "bid_steps", "free_rounds",
                      "ties", "bid_cells", "bid_bytes"):
            record.pop(field)
        for reason in ("clock_limit", "clock_overflow", "clock_invariant"):
            for strategy in (*runner.CONCAVE, *PLATEAUS):
                refusal = capture(reason=reason, strategy=strategy, fallback=True)["batches"][0]
                self.assertEqual(refusal["reason"], reason)
                with self.assertRaises(ValueError):
                    capture(reason=reason, strategy=strategy, fallback=True, bid_saturations=0)
            if reason == "clock_invariant":
                capture(strategy="endpoint-paired", reason=reason, fallback=True)
            else:
                with self.assertRaises(ValueError):
                    capture(strategy="endpoint-paired", reason=reason, fallback=True)
            for invalid in ({"fallback": False}, {"eligible": False}, {"strategy": "paired"}):
                with self.assertRaises(ValueError):
                    capture(**dict({"reason": reason, "fallback": True}, **invalid))

        for reason in ("capacity", "policy", "producer", "staging"):
            capture(reason=reason, fallback=True)
            with self.assertRaises(ValueError):
                capture(reason=reason, fallback=False)
            with self.assertRaises(ValueError):
                capture(reason=reason, fallback=True, eligible=False)

    def test_capture_rejects_truncated_oversized_and_malformed_markers(self):
        with TemporaryFile() as plan, TemporaryFile() as log:
            capture = paired_trace.Capture(plan, log)
            capture.begin()
            os.write(plan.fileno(), marker()[:-1])
            self.assertEqual(capture.finish("resume", None), {"error": "malformed_trace"})
            capture.begin()
            os.write(log.fileno(), b"not json\n")
            self.assertEqual(capture.finish("resume", "meeting"), {"error": "malformed_trace"})
            capture.begin()
            os.write(plan.fileno(), b"TL_CRJ_LOG write failed: ignored private path\n")
            self.assertEqual(capture.finish("resume", "meeting"), {"error": "malformed_trace"})
            capture.begin()
            with patch.object(paired_trace, "TRACE_LIMIT", 8):
                os.write(plan.fileno(), marker())
                self.assertEqual(capture.finish("resume", None), {"error": "trace_limit"})

    def test_runner_isolates_each_worker_and_keeps_timing_separate(self):
        name = "anchors-forced"
        query_hashes = json.loads((ROOT / (name + ".json")).read_bytes())["query_sha256"]
        selected = [q for q in ordered("full") if q.key in query_hashes]
        binary = self.root / "MANIFEST"
        binary.write_bytes(b"test input")
        source = runner.manifest(selected, "subset")
        source["query_sha256"] = query_hashes

        def start(worker, *, stderr=None):
            worker.starts += 1
            worker.test_log = stderr
            if stderr:
                os.write(stderr.fileno(), marker())  # startup count must be excluded

        def ask(worker, query):
            worker.assigned = getattr(worker, "assigned", 0) + 1
            if worker.assigned in (1, 6):
                worker.start()
            env = worker_env(worker.args)
            self.assertEqual(env["TL_CRJ_ANCHOR"], "early")
            self.assertEqual(env["TL_CRJ_DISJOINT"], "loop")
            if worker.test_log:
                self.assertIn("TRIPLELIGHT_TRACE_PLAN", env)
                os.write(worker.test_log.fileno(), marker(EARLY))
                with Path(env["TL_CRJ_LOG"]).open("ab") as f:
                    f.write(event())
            else:
                self.assertNotIn("TRIPLELIGHT_TRACE_PLAN", env)
                self.assertNotIn("TL_CRJ_LOG", env)
            if worker.assigned == 5:
                return dict(status="client_timeout", aborted=True, start=worker.starts, wall_ns=20), None
            return dict(status="memory_limit", start=worker.starts, wall_ns=20), None

        original = runner.receipt

        def fake_boot(*args):
            return dict(original(*args), boot="77f42517-04bb-4368-bdf7-354f05a57752")

        for phase in ("diagnostic", "timing"):
            output = self.root / phase
            command = [str(self.root), str(self.root), str(output), "--case-list", name,
                       "--anchor", "early", "--crj", "meeting", "--disjoint", "loop",
                       "--ids", str(binary), "--http", str(binary)]
            if phase == "timing":
                command.append("--timing")
            with patch.object(runner, "select", return_value=(name, selected)), \
                    patch.object(runner, "receipt", fake_boot), patch.object(runner, "manifest", return_value=source.copy()), \
                    patch.object(Worker, "start", start), patch.object(Worker, "ask", ask), redirect_stdout(StringIO()):
                self.assertEqual(runner.main(command), 0)
            summary = json.loads((output / "summary.json").read_bytes())
            self.assertEqual(summary["assigned_per_mode"], 10)
            self.assertEqual(summary["requested_disjoint"], "loop")
            self.assertEqual(summary["phase"], phase)
            samples = [json.loads(line) for line in (output / "samples.jsonl").read_text().splitlines()]
            self.assertEqual(len(samples), 20)
            self.assertTrue(all(("trace" in r) == ("wall_ns" not in r) == (phase == "diagnostic") for r in samples))
            if phase == "diagnostic":
                for mode in ("http", "ids"):
                    self.assertEqual(len(summary["modes"][mode]["workers"]), 2)
                    for process in summary["modes"][mode]["workers"].values():
                        self.assertEqual(process["observed"], {"early": 5})
                        self.assertEqual(process["crj_edges"], 35)
                with self.assertRaisesRegex(ValueError, "diagnostic clocks"):
                    paired_metrics.analyze([("test", output)])
            else:
                report = paired_metrics.analyze([("test", output)])
                self.assertEqual(report["protocol"]["panel"], name)
                self.assertEqual(report["pairs"][0]["groups"]["all"]["selected"], 10)
                samples[0]["wall_ns"] += 1
                (output / "samples.jsonl").write_text("".join(json.dumps(r) + "\n" for r in samples))
                with self.assertRaisesRegex(ValueError, "unbound subset"):
                    paired_metrics.analyze([("test", output)])


if __name__ == "__main__":
    unittest.main()
