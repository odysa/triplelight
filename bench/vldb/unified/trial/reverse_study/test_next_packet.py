"""Synthetic receipts only. No worker binary, archived queries or projection required."""

from copy import deepcopy
from hashlib import sha256
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import full_packet as full
import full_tables
import next_packet as study
import next_tables
import panel
import receipts as r
from test_receipts import capture


def tiny(name):
    cases = [
        ({"scan": [None, 7, 9]}, "mask-6", 3, None),
        ({"count": [3, [7, 9]]}, "scalar", 1, "3"),
        ({"join": [8, [1, 2, 3]]}, "join", 2, None),
        ({"reverse": [9, 7]}, "posting", 3, None),
    ] if name == "target" else [
        ({"range": [0, [], 0, None]}, "full-0", 4, None),
        ({"scan": [None, 7, None]}, "mask-2", 3, None),
    ]
    order = list(enumerate(cases))
    if name == "scans-1":
        order.reverse()
    gold = []
    for i, (label, (query, cohort, rows, scalar)) in enumerate(order):
        gold.append(dict(
            slot=i, label=str(label), op=next(iter(query)), cohort=cohort,
            rows=rows, scalar=scalar, fold=label + 1, sha256=sha256(r.encode(query)).hexdigest(),
        ))
    return dict(queries=[case[0] for _, case in order], gold=gold)


class NextProjection(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.args = SimpleNamespace(
            out=root / "run", spo=root / "rows", starts=1, seconds=10, scan_seconds=5,
            keep_images=False, arms=["A", "D-next"],
        )
        self.args.spo.write_bytes(bytes(4 * 24))
        for worker in set(study.WORKERS.values()):
            path = root / worker
            path.write_text(worker)
            setattr(self.args, worker, path)
        source = panel.resources.identity(self.args.spo)
        self.enterContext(patch.object(r, "archived", return_value=(source, [], [])))
        self.enterContext(patch.object(full, "packet", tiny))
        self.enterContext(patch.object(panel, "boot", return_value="b" * 64))
        self.enterContext(patch.object(panel, "capture", self.fake))
        self.enterContext(patch.object(study.time, "monotonic_ns", side_effect=count(0, 1_000_000)))
        self.enterContext(patch("builtins.print"))
        self.flags = {}

    def fake(self, folder, command, options, seconds, build=False):
        binary, reader, phase, _, output = command
        self.flags[folder] = options
        self.assertEqual(binary.name, study.WORKERS[reader])
        self.assertEqual(seconds, 5 if folder.parent.name == "scans" else 10)
        engine = "A-production" if reader == "A" else reader
        size = dict(payload=7, navigation=3, replicas=1, framing=1, total=12)
        grammar = dict(edges=4, owner_payload_bytes=3, owner_navigation_bytes=1)
        if build:
            output.write_bytes(bytes(size["total"]))
            log = [dict(
                engine=engine, format="unified-build-v1", size=size,
                input_rows=4, load_ns=1, build_ns=20, persist_ns=2,
            )]
            if reader.startswith("F-shift"):
                log[0]["grammar"] = grammar
        else:
            proof = phase == "proof"
            packet = tiny(output.stem.rsplit("-", 1)[0])
            repeat = 1 if proof else 2
            self.assertEqual(r.decode(output.read_bytes()), packet["queries"] * repeat)
            log = [dict(
                engine=engine, format="unified-query-v1", proof=proof, native=False,
                size=size, queries=len(packet["gold"]) * repeat, open_ns=3,
            )]
            if reader.startswith("F-shift"):
                log[0].update(grammar=grammar, resident_extra_bytes=5, resident_bytes=22, decoded_ns=2, transpose_ns=1)
            for i, gold in enumerate(packet["gold"] * repeat):
                row = dict(
                    slot=i, ns=10 if reader == "A" else [15, 16, 9, 12][gold["slot"]],
                    rows=gold["rows"], scalar=gold["scalar"], fold=gold["fold"],
                    metered=reader != "A", read_bytes=None if reader == "A" else 75,
                    decoded=gold["rows"], buffered=2, sorted=1, sha256=gold["sha256"] if proof else None,
                )
                if proof:
                    row["extra"] = None
                log.append(row)
        folder.mkdir(parents=True)
        (folder / "stdout").write_bytes(b"".join(r.encode(item) + b"\n" for item in log))
        (folder / "stderr").touch()
        return capture(log, build)

    def recorded(self):
        study.run(self.args)
        return study.collect(self.args.out)

    def test_crossed_workers_and_charges(self):
        self.args.starts = 2
        self.args.arms = [*study.DEFAULT, "H-pure", "F-shift-scalar"]
        doc = self.recorded()
        plan = doc["plan"]
        report = study.audit(doc, study.plan_sha(plan))
        full_tables.write(self.args.out / "tables", report)
        self.assertEqual([s["arm"] for s in doc["starts"]], plan["arms"] + plan["arms"][::-1])
        self.assertEqual(len(report["events"]), 12 * (4 + 2) * 3)
        self.assertEqual(len(report["slots"]), 10 * (4 + 2) * 2)
        root = self.args.out / "runs"
        self.assertEqual(self.flags[root / "0-4-H-pure/proof"]["TL_BRICKS_BP"], "0")
        self.assertEqual(self.flags[root / "0-2-H-bricks/time"]["TL_BRICKS_BP"], "400")
        self.assertTrue(self.flags[root / "0-0-A/proof"]["TRIPLELIGHT_TRACE_BLOCK_CACHE"])
        self.assertEqual(self.flags[root / "0-0-A/time"], {})
        self.assertEqual(report["starts"][0]["load_build_persist_ns"], 23)
        self.assertEqual(report["starts"][0]["build_plus_both_timed_processes_ns"], 30_000)
        self.assertEqual(report["events"][0]["read_bytes"], None)
        self.assertEqual([e["output_bytes"] for e in report["events"][:4]], [72, 16, 32, 24])
        mirrored = [e for e in report["events"] if e["trial"] == 1 and e["packet"] == "scans"]
        self.assertEqual([(e["label"], e["scan_order"]) for e in mirrored[:2]], [("1", "POS"), ("0", "SPO")])
        self.assertEqual(next_tables.scan_order({"scan": [None, None, None]}), "OPS")
        broad = next(t for t in report["totals"] if t["group"] == "all_rows" and t["arm"] == "H-bricks")
        self.assertEqual((broad["sorted"], broad["buffered"], broad["output_bytes"]), (1, 2, 96))
        self.assertIn(5, [p["resident_extra_bytes"] for p in report["processes"]])
        pairs = report["regressions"][0]
        self.assertEqual((pairs["gt_1_5x"], pairs["p99_ns"], pairs["control_p99_ns"]), (1, 16, 10))
        self.assertTrue(pairs["p99_gt_1_5x"])
        self.assertFalse(report["slots"][0]["gt_1_5x"])  # equality is not a violation
        doc["starts"][3]["proof"]["log"][0]["transpose_ns"] = 2
        with self.assertRaisesRegex(ValueError, "resident reconstruction"):
            study.audit(doc)

    def test_torn_timeout_wrong_answer_and_build_failure_preserve_plans(self):
        doc = self.recorded()
        candidate = doc["starts"][1]
        candidate["proof"]["log"][1]["sha256"] = "0" * 64
        del candidate["time"]
        scan = candidate["scans"]["time"]
        scan["resources"].update(status="timeout", exit_code=-9)
        del scan["log"][2:]
        report = study.audit(doc)
        self.assertEqual(len(report["events"]), 36)
        self.assertEqual(report["summary"]["coverage"]["target/first"]["verdicts"]["blocked"], 4)
        self.assertEqual(report["summary"]["coverage"]["target/proof"]["verdicts"]["wrong"], 1)
        self.assertEqual(report["summary"]["coverage"]["scans/first"]["verdicts"]["timeout"], 1)
        self.assertIsNone(report["starts"][1]["build_plus_both_timed_processes_ns"])
        self.assertTrue(all(pair["gt_1_5x"] is None for pair in report["regressions"]))
        self.assertEqual([p["state"] for p in report["slots"]].count("resolved"), 1)
        candidate["build"]["resources"].update(status="oom", exit_code=-9)
        candidate["build"]["log"] = []
        candidate["scans"] = {}
        del candidate["proof"], candidate["image"]
        report = study.audit(doc)
        self.assertEqual(report["starts"][1]["build_status"], "oom")
        self.assertEqual([p["state"] for p in report["slots"]], ["unavailable"] * 12)

    def test_zero_tick_and_paired_tails(self):
        doc = self.recorded()
        doc["starts"][1]["time"]["log"][1]["ns"] = 0
        # Equal marginal tails can hide a different slow slot.
        doc["starts"][0]["time"]["log"][5]["ns"] = 16
        report = study.audit(doc)
        first, warm = [p for p in report["regressions"] if p["packet"] == "target" and p["group"] == "all"]
        self.assertEqual(first["unresolved"], 1)
        self.assertIsNone(first["gt_1_5x"])
        self.assertEqual(first["observed_gt_1_5x"], 1)
        self.assertFalse(warm["p99_gt_1_5x"])
        self.assertTrue(warm["p99_paired_ratio_gt_1_5x"])

    def test_pinned_plan_artifacts_and_no_missing_attempt(self):
        doc = self.recorded()
        with self.assertRaisesRegex(ValueError, "different registered plan"):
            study.audit(doc, "1" * 64)
        for change in (
            lambda d: d["starts"].pop(),
            lambda d: d["starts"][1].pop("scans"),
            lambda d: d["starts"][1]["scans"].pop("proof"),
            lambda d: d["starts"][1]["time"].update(request_sha256="4" * 64),
            lambda d: d["starts"][1]["binary"].update(sha256="4" * 64),
            lambda d: d["plan"]["requests"].pop("target-time.json"),
            lambda d: d["plan"]["source"].update(sha256="4" * 64),
            lambda d: d["plan"]["options"]["D-next"][1].update(UNPAID="true"),
            lambda d: d["starts"][1].update(boot="5" * 64),
            lambda d: d["starts"][1].update(start_ns=0),
            lambda d: d["starts"][1]["build"]["log"][0]["size"].update(replicas=100),
        ):
            broken = deepcopy(doc)
            change(broken)
            with self.assertRaises(ValueError):
                study.audit(broken)
        (self.args.out / "queries/scans-0-proof.json").unlink()
        with self.assertRaisesRegex(ValueError, "request inventory"):
            study.collect(self.args.out)


if __name__ == "__main__":
    unittest.main()
