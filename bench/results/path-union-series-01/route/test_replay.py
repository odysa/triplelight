"""Mutation checks against the redacted corpus. No writes, network calls or live workers."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify as v
from metrics import estimates, probes, Tables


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
        with self.assertRaisesRegex(ValueError, "diagnostic bytes"):
            self.call(trace=self.segment + b"unassigned log\n")

    def test_depth_and_heap(self):
        guard, _ = v.load("guard1")
        cases = v.decode(guard["plan/cases.json"])
        for job in ("009", "010", "011", "012"):
            rows = [
                v.decode(r) for r in guard["run/" + job + "/samples.jsonl"].splitlines(keepends=True)
            ]
            e = next(r["score"]["event"] for r in rows if r["case"] == "boundary_deep32")
            case = cases["boundary_deep32"]
            v.accounting.membership.validate(e, case, 1)
            self.assertEqual(e["status"], "accepted")
            with self.assertRaises(ValueError):
                v.accounting.membership.validate(dict(e, stack_bytes=16), case, 1)
            if e["mode"] != "bits":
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
        self.assertEqual(v.captures.route("V", "diagnostic", item, self.case, None, 64), "accepted")
        with self.assertRaises(ValueError):
            v.captures.route("I", "diagnostic", item, self.case, None, 64)
        with self.assertRaises(ValueError):
            v.captures.route("V", "repeat", item, self.case, None, 64)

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

    def test_direction_and_early_stop(self):
        rows = v.decode((v.DATA / "truth02.json").read_bytes())[0]["effects"]
        obs = {(r["case"], r["arm"]): r for r in rows if r["api"] == "ids"}
        self.assertEqual(obs["overlap", "V"]["net_saved"], -257)
        self.assertEqual(obs["pure", "R"]["unsaved"], 129)
        self.assertEqual(obs["pure_swapped", "R"]["unsaved"], 0)
        self.assertEqual(obs["alt", "V"]["fill_shifted"], 128)

    def test_filtered_path_footprint(self):
        raw = v.decode(self.files["report.json"])
        cases = v.decode(self.files["plan/cases.json"])
        event = next(
            r["event"] for r in raw["diagnostic"] if r["case"] == "selective" and r["arm"] == "V"
        )
        event["singleton"] -= 1
        with self.assertRaisesRegex(ValueError, "filtered path"):
            probes("small", cases, raw["diagnostic"], Tables(), raw["probe_deltas"], [])

    def test_mutations_of_signed_costs(self):
        f, _ = v.load("adversary")
        cases = v.decode(f["plan/cases.json"])
        report = v.decode(f["report.json"])
        effects = v.decode((v.DATA / "truth02.json").read_bytes())[0]["effects"]

        def replay(delta, attribution):
            probes("adversary", cases, report["diagnostic"], Tables(), delta, attribution)

        base = report["probe_deltas"]
        replay(base, effects)
        wrong = deepcopy(base)
        item = next(r for r in wrong if r["case"] == "overlap" and r["baseline"] == "R")
        item["delta"]["total"] *= -1
        with self.assertRaisesRegex(ValueError, "producer probe delta"):
            replay(wrong, effects)
        bad = deepcopy(effects)
        item = next(r for r in bad if r["case"] == "pure" and r["arm"] == "R")
        item["edge_saved"] = item["directed"]
        with self.assertRaisesRegex(ValueError, "probe attribution"):
            replay(base, bad)
        with self.assertRaisesRegex(ValueError, "repeated attribution"):
            replay(base, effects + effects[:1])

    def test_reject_reordered_registration(self):
        bad = v.DATA / "matrix02/registration.json"
        with self.assertRaises(ValueError):
            v.reference.registration_index(bad, v.INDEX["02"], False)
        with self.assertRaises(ValueError):
            v.reference.registration_index(bad, v.INDEX["01"], True)

    def test_mutated_bodies(self):
        archive = v.answers(v.DATA, "adversary")
        panel = next(v.reference.panels(adversary=True))

        def verify(p):
            return v.captures.evaluate(p, panel, archive["plan"])

        self.assertTrue(verify(archive)["all_correct"])
        fewer = deepcopy(archive)
        fewer["rows"].pop()
        with self.assertRaisesRegex(ValueError, "call order"):
            verify(fewer)
        forged = deepcopy(archive)
        first = forged["rows"][0]
        first[9]["singleton"] -= 1
        self.assertFalse(verify(forged)["admission"])
        bodies = deepcopy(archive)
        answers = bodies["bodies"]
        key = next(iter(answers))
        answers[key] = "e30="
        with self.assertRaises(ValueError):
            verify(bodies)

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
        self.assertEqual(len(estimates(data, "ids_ns", ["base"], report)), 15)
        altered = deepcopy(report)
        altered["clocks"]["native"]["ratio"]["T_over_R"]["per_block"][5] += 0.25
        with self.assertRaisesRegex(ValueError, "paired ratios"):
            estimates(data, "ids_ns", ["base"], altered)
        report["clocks"]["native"]["latency"]["R"]["p99_ns"] += 1
        with self.assertRaisesRegex(ValueError, "nearest rank"):
            estimates(data, "ids_ns", ["base"], report)


if __name__ == "__main__":
    unittest.main()
