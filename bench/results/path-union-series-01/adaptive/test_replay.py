"""Mutation checks against the redacted corpus. No writes, network calls or live workers."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify as v
from metrics import estimates


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        manifests = v.integrity()
        cls.files = v.load("small", manifests)
        cls.plan = v.decode(cls.files["plan/plan.json"])
        cls.start = v.decode(cls.files["run/start.json"])
        cls.archive = v.answers(v.DATA, "small")
        cls.job = cls.plan["schedule"][0]
        cls.bodies = v.body_index(cls.archive, "small/run/", manifests[2])
        cls.row = v.decode(cls.files["run/001/samples.jsonl"].splitlines(keepends=True)[0])
        initial = v.decode(cls.files["run/001/receipt.json"])["initial_stderr"]
        cls.segment = cls.files["run/001/stderr"][initial : cls.row["stderr_end"]].encode()
        cls.case = v.decode(cls.files["plan/cases.json"])[cls.row["case"]]

    def worker(self, **replacements):
        files = self.files | {"run/001/" + k: s for k, s in replacements.items()}
        return v.run_worker(
            files, self.job, self.archive["workers"][0], self.plan, self.start, 0, lambda *_: None
        )

    def call(self, *, record=None, trace=None, receipt=None, bodies=None):
        return v.sample(
            self.job,
            self.case,
            record or self.row,
            self.segment if trace is None else trace,
            64,
            receipt or self.archive["rows"][0],
            self.bodies if bodies is None else bodies,
            set(),
        )

    def test_clean(self):
        rss, _ = self.worker()
        self.assertGreater(rss, 0)
        count, event = self.call()
        self.assertEqual((count, event["event"]["status"]), (0, "accepted"))

    def test_arm_and_exit(self):
        launch = v.decode(self.files["run/001/launch.json"])
        launch["env"].pop("TL_PATH_UNION")
        with self.assertRaisesRegex(ValueError, "controls"):
            self.worker(**{"launch.json": v.encode(launch)})
        receipt = v.decode(self.files["run/001/receipt.json"])
        with self.assertRaisesRegex(ValueError, "worker end"):
            self.worker(**{"receipt.json": v.encode(dict(receipt, forced=True))})

    def test_loss_and_offsets(self):
        samples = self.files["run/001/samples.jsonl"]
        with self.assertRaisesRegex(ValueError, "worker seals"):
            self.worker(**{"samples.jsonl": samples.split("\n", 1)[1]})
        with self.assertRaisesRegex(ValueError, "unassigned log"):
            self.worker(stderr=self.files["run/001/stderr"] + "extra\n")

    def test_counter_semantics(self):
        for trace in (
            b"",
            self.segment.replace(b"rank_bytes=2", b"rank_bytes=4"),
            self.segment.replace(b"domain_complete=1", b"domain_complete=0"),
        ):
            with self.subTest(trace=trace), self.assertRaises(ValueError):
                self.call(trace=trace)
        guard = v.load("guard1", v.integrity())
        rows = [v.decode(x) for x in guard["run/012/samples.jsonl"].splitlines(keepends=True)]
        events = {r["case"]: r["score"]["event"] for r in rows}
        refused = events["boundary_deep32"]
        self.assertEqual(
            (refused["candidates"], v.accounting.interpretation(refused)["candidates"]),
            (65536, "lower_bound"),
        )
        with self.assertRaises(ValueError):
            v.accounting.one_pass(dict(refused, rank_bytes=4), 1)
        partial = events["boundary_deep16"]
        self.assertEqual(partial["stack_capacity"], 12288)
        with self.assertRaises(ValueError):
            v.accounting.one_pass(dict(partial, stack_capacity=8192), 1)

    def test_binding_and_answer(self):
        with self.assertRaisesRegex(ValueError, "body bag"):
            self.call(bodies={})
        with self.assertRaisesRegex(ValueError, "independent call"):
            self.call(receipt=self.archive["rows"][1])
        with self.assertRaisesRegex(ValueError, "invalid refusal"):
            self.call(
                record=dict(self.row, record=dict(self.row["record"], status="memory_limit"), body=None)
            )

    def test_mismatched_native_clock(self):
        with self.assertRaisesRegex(ValueError, "native clock"):
            self.call(record=dict(self.row, record=dict(self.row["record"], http_ns=self.row["end_ns"])))

    def test_block_and_quantile(self):
        data = {}
        for job in self.plan["schedule"]:
            if job["api"] == "ids" and job["block"]:
                lines = self.files["run/" + job["name"] + "/samples.jsonl"]
                for line in lines.splitlines(keepends=True):
                    row = v.decode(line)
                    if row["phase"] == "first" and row["case"] == "base":
                        data[job["block"], job["arm"], "base"] = row["record"]
        report = v.decode(self.files["replay.json"])["timing"]["ids_first"]["cases"]["base"]
        self.assertEqual(len(estimates(data, "ids_ns", ["base"], report)), 15)
        altered = deepcopy(report)
        altered["clocks"]["native"]["ratio"]["S_over_U"]["per_block"][5] += 0.25
        with self.assertRaisesRegex(ValueError, "paired ratios"):
            estimates(data, "ids_ns", ["base"], altered)
        report["clocks"]["native"]["latency"]["A"]["p99_ns"] += 1
        with self.assertRaisesRegex(ValueError, "nearest rank"):
            estimates(data, "ids_ns", ["base"], report)


if __name__ == "__main__":
    unittest.main()
