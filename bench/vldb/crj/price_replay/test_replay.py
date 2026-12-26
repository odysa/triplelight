"""Offline regression checks. No collection or native executable is used."""

from collections import Counter
from copy import deepcopy
import csv
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

if __package__:
    from . import evidence, oracle, replay, workload
else:
    import evidence
    import oracle
    import replay
    import workload


class Regression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = replay.run(with_steps=True)
        cls.report, cls.calls, cls.prices, cls.deltas, cls.steps = cls.data

    def test_complete_census(self):
        self.assertEqual(len(self.calls), 864)
        self.assertEqual(len(self.prices), 280)
        self.assertEqual(len(self.steps), 280)
        self.assertEqual(
            Counter(r["status"] for r in self.calls), {"ok": 812, "timeout": 26, "memory_limit": 26}
        )
        self.assertEqual(sum(c["rows"] for c in self.calls), 4826)
        self.assertEqual(sum(c["rows"] == 0 and c["status"] == "ok" for c in self.calls), 18)
        self.assertEqual(
            self.report["work"],
            dict(
                F=20780,
                U=7922,
                R=12016,
                edges=29098,
                list_ends=3698,
                skipped_vertices=168,
                certificate_roots=116,
            ),
        )
        self.assertEqual(sum(len(row["steps"]) for row in self.steps), 20780)

    def test_equivalence(self):
        self.assertEqual(
            [(b["count"], b["numeric_equal"]) for b in self.report["bridges"]],
            [(18, 14), (20, 20), (32, 32)],
        )
        changed = {
            (j["case"], j["side"])
            for b in self.report["bridges"]
            for j in b["links"]
            if not j["numeric_equal"]
        }
        self.assertEqual(
            changed, {(c, s) for c in ("threshold", "tie") for s in ("forward", "reverse")}
        )
        self.assertEqual(self.report["stamp_count"], 9)
        self.assertEqual(len({r["manifest_sha256"] for r in self.report["blocks"]}), 3)

    def test_failure_boundaries(self):
        failures = Counter((m["version"], m["price"]) for m in self.report["diagnostics_outside"])
        self.assertEqual(failures, {(7, "distinct"): 24, (8, "charged"): 6, (11, "distinct"): 2})
        for row in self.prices:
            if row["case"] == "scc":
                self.assertEqual((row["opt_distinct"], row["opt_fixed"]), (7, 14))
                self.assertEqual(row["distinct"], 17 if row["version"] == 11 else 16)
            if row["case"] == "decoy":
                self.assertEqual((row["declared_roots"], row["paid_roots"]), (3, 2))
                self.assertEqual((row["opt_distinct"], row["opt_fixed"]), (8, 15))
            if row["case"] == "late" and row["version"] == 15:
                self.assertEqual((row["charged"], row["opt_reordered"]), (209, 47))
                self.assertFalse(row["reordered_within_paid"])

    def test_no_dropped_regressions(self):
        self.assertEqual(len(self.deltas), 404)
        self.assertEqual(sum(r["query_peak_minus_off"] > 0 for r in self.prices), 183)
        subset = [r for r in self.deltas if (r["before"], r["after"]) == (11, 13)]
        self.assertEqual(Counter(d["charged"] for d in subset), {-1: 2, 0: 18})
        self.assertEqual(Counter(d["search_peak"] for d in subset), {96: 4, 0: 16})
        subset = [r for r in self.deltas if (r["before"], r["after"]) == (14, 15)]
        self.assertEqual(len(subset), 32)
        self.assertTrue(all(d[k] == 0 for d in subset for k in replay.COSTS))

    def test_trace_mutations(self):
        witness = next(r for r in self.steps if r["version"] == 15 and r["case"] == "free-skip")
        graph = oracle.parse_graph(workload.graph_bytes(witness["panel"]))
        for section, column in (("events", 4), ("events", 5), ("skips", 4), ("decisions", 3)):
            tape = deepcopy(witness["tape"])
            tape[section][0][column] = -1
            with self.subTest(section=section, column=column), self.assertRaises(ValueError):
                oracle.replay(*graph[:2], tape, 15, "union-posting-meeting", witness["side"])

    def test_export(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / "results"
            replay.export(output, self.data, True)
            for name, count in (("outcomes", 864), ("prices", 280), ("deltas", 404)):
                with (output / (name + ".csv")).open(encoding="utf-8", newline="") as stream:
                    self.assertEqual(len(list(csv.DictReader(stream))), count)
            self.assertEqual(len(list((output / "inputs").glob("*.nt"))), 3)
            self.assertEqual(len(list((output / "inputs").glob("*.rq"))), 34)
            with self.assertRaises(FileExistsError):
                replay.export(output, self.data, False)


class Controls(unittest.TestCase):
    def test_duplicate_keys_and_nonfinite_values(self):
        for raw in (b'{"a":1,"a":1}', b'{"a":NaN}'):
            with self.assertRaises(ValueError):
                oracle.load(raw)

    def test_altered_capture_rejected(self):
        cap = evidence.Capture()
        ref = cap.index["blocks"][0]
        plan = cap.record(ref["plan"])
        cap.blobs[plan["graph"]["sha256"]] += b"\n"
        with self.assertRaisesRegex(ValueError, "graph"):
            evidence.audit_block(cap, ref)

    def test_wrong_type_even_with_correct_lexical_value(self):
        obj = dict(
            head={"vars": ["s", "t", "w"]},
            results={"bindings": [{k: dict(type="literal", value="urn:mh:a") for k in "stw"}]},
        )
        raw = oracle.encode(obj)
        frame = f"ok 1 1 {len(raw)}\n".encode() + raw
        with self.assertRaisesRegex(ValueError, "non-IRI"):
            evidence.frame(BytesIO(frame), "ok", Counter([("urn:mh:a",) * 3]))

    def test_free_skip_and_empty_response(self):
        self.assertEqual(len(workload.answer("free-skip", "forward")), 1)
        self.assertEqual(workload.answer("stop", "reverse"), Counter())
        with self.assertRaises(ValueError):
            evidence.frame(BytesIO(b"timeout 1 1 0\n"), "timeout", Counter())

    def test_classification_of_repeated_ticket(self):
        direct = workload.answer("tie", "forward")
        first = workload.tickets("tie")[0]
        self.assertEqual(direct[first], 2)
        self.assertEqual(direct[first[:2] + ("urn:mh:more",)], 1)

    def test_reordered_comparison(self):
        graph = {4: [2, 60], 60: [100], **{z: [100] for z in range(10, 20)}}
        back = {100: [*range(10, 20), 60], 60: [4], 2: [4]}
        costs, _ = oracle.prices(graph, back, [4, 2], 100, True)
        self.assertEqual(
            [costs[k] for k in ("fixed", "reordered", "distinct")], [[6, 0], [5, 0], [5, 0]]
        )


if __name__ == "__main__":
    unittest.main()
