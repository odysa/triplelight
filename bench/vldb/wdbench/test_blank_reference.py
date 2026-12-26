"""Tiny isolated-blank protocol tests. No graph, JVM or server is needed."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from bench.vldb.wdbench import blank_reference as ref
from prepare import Case


def observed(rows, reported=None):
    case = Case("paths", 1, b"SELECT * WHERE { ?x1 <urn:p> ?x2 }")
    body = dict(head=dict(vars=["x1", "x2"]), results=dict(bindings=rows))
    frame = dict(status="ok", start=1, jena_ns=1, wall_ns=2, jena_rows=len(rows) if reported is None else reported)
    return ref.observe(Mock(ask=Mock(return_value=(frame, ref.encoded(body)))), case, {})


def blank(name):
    return dict(type="bnode", value=name)


def completion(key, bag, **more):
    return dict(case=key, status="ok", start=1, bytes=128, jena_ns=1, wall_ns=2,
                jena_rows=bag[0], typed=bag, **more)


class Protocol(unittest.TestCase):
    def test_grouped_multisets_and_unbound_cells(self):
        def rows(a, b):
            row = {"x1": blank(a), "x2": dict(type="literal", value="x", **{"xml:lang": "fr"})}
            return [row, row, {"x2": blank(b)}, {"x1": blank(a), "x2": blank(a)}]

        first = observed(rows("a", "b"))
        self.assertEqual(first["blank_nodes"], 2)
        self.assertEqual(first["typed"], observed(rows("b", "c")[::-1])["typed"])
        self.assertNotEqual(first["typed"], observed(rows("a", "a"))["typed"])
        self.assertNotEqual(first["typed"], observed(rows("a", "b")[1:])["typed"])

    def test_joint_labels_and_invalid_frames_are_never_answers(self):
        cells = [{"x1": blank("a"), "x2": blank("b")}]
        for result, status in ((observed(cells), "unsupported_bnode"), (observed(cells, 2), "invalid_answer"),
                               (observed([{"x1": blank("")}]), "invalid_answer")):
            self.assertEqual(result["status"], status)
            self.assertNotIn("typed", result)

    def test_count_only_and_cross_digest_disagreement(self):
        key = ref.scope.OPEN
        plan = ref.parse(ref.PLAN.read_bytes())
        target = plan["targets"][key]
        bag = [target["rows"], "0" * 64]
        self.assertEqual(ref.outcome(completion(key, bag), plan), "missing_blank")
        self.assertEqual(ref.outcome(completion(key, [1, bag[1]], blank_nodes=1), plan), "count_mismatch")
        sample = completion(key, bag, blank_nodes=99, open_bag=target["bag"])
        self.assertEqual(ref.outcome(sample, plan), "ok")
        sample.update(open_bag=dict(target["bag"], modulo_blank_sha256="1" * 64))
        self.assertEqual(ref.outcome(sample, plan), "open_mismatch")

    def test_control_failure_disallows_targets(self):
        plan = ref.parse(ref.PLAN.read_bytes())
        selected = [Mock(key=k) for k in plan["order"]]
        controls = [completion(k, v) for k, v in plan["controls"].items()]
        controls[0]["typed"] = [0, "0" * 64]
        report = ref.summarize(plan, selected, controls)
        self.assertEqual(report["coverage"]["all"], {"unattempted": 43})
        self.assertFalse(report["answers"])
        with self.assertRaises(ValueError):
            ref.summarize(plan, selected, controls[:-1])

    def test_complete_denominator_and_partial_exclusion(self):
        plan = ref.parse(ref.PLAN.read_bytes())
        selected = [Mock(key=k) for k in plan["order"]]
        samples = [completion(k, v) for k, v in plan["controls"].items()]
        samples.extend(dict(case=k, status="timeout", start=1, wall_ns=1, jena_ns=1) for k in plan["targets"])
        samples[-1].update(status="unsupported_bnode", bytes=100, jena_rows=783)
        report = ref.summarize(plan, selected, samples)
        self.assertEqual(report["coverage"]["all"], {"timeout": 42, "unsupported_bnode": 1})
        self.assertFalse(report["answers"])
        samples[-1]["typed"] = [783, "0" * 64]
        with self.assertRaises(ValueError):
            ref.summarize(plan, selected, samples)

    @unittest.skipUnless(os.environ.get("WDBENCH"), "requires pinned private Queries/")
    def test_registered_replay(self):
        source = Path(os.environ["WDBENCH"])
        plan, selected = ref.registered(source)
        self.assertEqual(len(selected), 46)
        _, jars = ref.java.dependencies()
        runtime = dict(graph=plan["graph"], registration_sha256=ref.REGISTRATION, engine=ref.ENGINE,
                       heap_mib=4096, java="test", artifacts_sha256=jars | dict.fromkeys(ref.CLASS_FILES, "a" * 64))
        samples = [completion(k, v) for k, v in plan["controls"].items()]
        for k in plan["targets"]:
            if k == "c2rpqs/317":
                result = observed([{"x1": blank("private-label")}] * 21)
                samples.append(dict(result, case=k))
            else:
                samples.append(dict(case=k, status="timeout", start=1, wall_ns=1, jena_ns=1))
        with TemporaryDirectory() as folder:
            output = Path(folder)
            (output / "runtime.json").write_bytes(ref.encoded(runtime))
            ledger = output / "samples.jsonl"
            ledger.write_text("".join(json.dumps(r) + "\n" for r in samples))
            self.assertNotIn("private-label", ledger.read_text())
            path = output / "reference.json"
            path.write_bytes(ref.encoded(ref.document(source, output)))
            data = ref.verify(source, output)
            self.assertEqual(list(data["answers"]), ["c2rpqs/317"])
            with self.assertRaisesRegex(ValueError, "blank-node protocol"):
                ref.run.reference(path, {})
            with ledger.open("a") as stream:
                print(json.dumps(samples[-1]), file=stream)
            with self.assertRaisesRegex(ValueError, "partial attempt"):
                ref.verify(source, output)


if __name__ == "__main__":
    unittest.main()
