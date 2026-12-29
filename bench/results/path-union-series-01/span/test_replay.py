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
        v.integrity()
        cls.files, _ = v.load("small")
        cls.plan = v.decode(cls.files["plan/plan.json"])
        cls.start = v.decode(cls.files["run/start.json"])
        cls.archive = v.answers(v.DATA, "small")
        cls.job = cls.plan["schedule"][0]
        cls.bodies, cls.errors = v.body_index(cls.archive)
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
            self.errors,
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
            self.segment.replace(b"id_peak_bytes=40", b"id_peak_bytes=64"),
            self.segment.replace(b"component_peak_bytes=648", b"component_peak_bytes=656"),
            self.segment.replace(b"fresh_bytes=8", b"fresh_bytes=16"),
            self.segment.replace(b"domain_complete=1", b"domain_complete=0"),
        ):
            with self.subTest(trace=trace), self.assertRaises(ValueError):
                self.call(trace=trace)
        guard, _ = v.load("guard1")
        rows = [v.decode(x) for x in guard["run/015/samples.jsonl"].splitlines(keepends=True)]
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

    def test_mark_and_stack_charge(self):
        guard, _ = v.load("guard1")
        cases = v.decode(guard["plan/cases.json"])
        for job in ("016", "017", "018"):
            rows = [v.decode(r) for r in guard["run/" + job + "/samples.jsonl"].splitlines(keepends=True)]
            e = next(r["score"]["event"] for r in rows if r["case"] == "boundary_deep32")
            case = cases["boundary_deep32"]
            v.accounting.membership.validate(e, case, 1)
            self.assertEqual(e["status"], "accepted")
            with self.assertRaises(ValueError):
                v.accounting.membership.validate(dict(e, stack_bytes=16), case, 1)
            if e["mode"] == "span":
                self.assertEqual(e["component_peak_bytes"], 683664)
                with self.assertRaises(ValueError):
                    v.accounting.membership.validate(dict(e, id_peak_bytes=e["id_bytes"] - 8), case, 1)

    def test_refusal_identity(self):
        packet = v.answers(v.DATA, "pressure32")
        row = next(r for r in packet["rows"] if r[3] == "memory_limit" and r[6] == 503)
        _, errors = v.body_index(packet)
        v.captures.http_failure("memory_limit", 503, errors[row[10]])
        with self.assertRaisesRegex(ValueError, "misclassified"):
            v.captures.http_failure("memory_limit", 503, b"query timed out")
        with self.assertRaises(ValueError):
            v.captures.http_failure("memory_limit", 503, None)

    def test_trace_route(self):
        item = self.row["score"]["event"]
        self.assertEqual(v.captures.route("T", "diagnostic", item, self.case, None, 64), "accepted")
        with self.assertRaises(ValueError):
            v.captures.route("I", "diagnostic", item, self.case, None, 64)
        with self.assertRaises(ValueError):
            v.captures.route("T", "repeat", item, self.case, None, 64)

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

    def test_report_direction(self):
        from xml.etree import ElementTree

        tables = {k: (v.HERE / (k + ".tsv")).read_text() for k in ("footprint", "labels")}
        graphic = v.figure.render(tables)
        self.assertEqual(graphic, (v.HERE / "tradeoff.svg").read_text())
        self.assertIn("T ran slower", "".join(ElementTree.fromstring(graphic).itertext()))
        summary = [line.split("\t") for line in (v.HERE / "overview.tsv").read_text().splitlines()[1:]]
        self.assertEqual([r[:3] for r in summary if float(r[3]) > 1], [["small", "http", "first"]])
        self.assertEqual(sum(int(r[-1]) for r in summary), 60)

    def test_block_and_quantile(self):
        data = {}
        for job in self.plan["schedule"]:
            if job["api"] == "ids" and job["block"]:
                lines = self.files["run/" + job["name"] + "/samples.jsonl"]
                for line in lines.splitlines(keepends=True):
                    row = v.decode(line)
                    if row["phase"] == "first" and row["case"] == "base":
                        data[job["block"], job["arm"], "base"] = row["record"]
        report = v.decode(self.files["report.json"])["timing"]["ids_first"]["cases"]["base"]
        self.assertEqual(len(estimates(data, "ids_ns", ["base"], report)), 36)
        altered = deepcopy(report)
        altered["clocks"]["native"]["ratio"]["I_over_T"]["per_block"][5] += 0.25
        with self.assertRaisesRegex(ValueError, "paired ratios"):
            estimates(data, "ids_ns", ["base"], altered)
        report["clocks"]["native"]["latency"]["A"]["p99_ns"] += 1
        with self.assertRaisesRegex(ValueError, "nearest rank"):
            estimates(data, "ids_ns", ["base"], report)


if __name__ == "__main__":
    unittest.main()
