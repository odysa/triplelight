"""Scorecard transitions, extension and archive tamper checks using tiny synthetic replies."""
import unittest
from unittest.mock import patch

import scorecard as sc
import seed_bundle as bundle
from seed_capture import digest, encode
from seed_probes import literal, probes


class Scorecard(unittest.TestCase):
    def test_each_transition(self):
        good = dict(verdict="match", bag="a")
        base = dict(verdict="control", bag="a")
        old = dict(verdict="different", bag="b")
        new = dict(verdict="different", bag="c")
        none = dict(verdict="incomplete", bag=None)
        limit = dict(verdict="inconclusive", bag="b")
        for a, b, label in [
            (good, good, "retained"), (base, old, "new"), (old, good, "recovered"),
            (old, old, "unchanged_defect"), (old, new, "changed_defect"),
            (none, old, "incomplete"), (old, limit, "inconclusive"), (limit, none, "incomplete")
        ]:
            self.assertEqual(sc.transition(a, b), label)

    def test_missing_main_cannot_validate_an_ambiguous_fold(self):
        case = probes()["i-hit-fold"]
        runs = {r for edge in sc.EDGES for r in edge}
        key = "i-hit-fold"
        answers = {r: {key: case.rows} for r in runs}
        answers[sc.BASE][key] = None
        report = sc.score({key: case}, answers, "x")
        self.assertTrue(all(v["counts"] == {"incomplete": 1} for v in report["runs"].values()))

    def test_row_order_and_multiplicity(self):
        rows = [dict(x=literal(1)), dict(x=literal(1)), dict(x=literal(2))]
        self.assertEqual(sc.signature(rows), sc.signature(list(reversed(rows))))
        self.assertNotEqual(sc.signature(rows), sc.signature(rows[1:]))
        self.assertNotEqual(sc.signature([]), sc.signature(None))


def example(cases):
    files = bundle.fixed(cases)
    layouts = {}
    for layout in ["legacy", "source"]:
        images = {"MANIFEST", "dictionary.unified", "spo", "pos", "pso", "osp"}
        if layout == "source":
            images.add("values")
        wires = {}
        for key, p in cases.items():
            raw = encode(dict(head=dict(vars=p.columns), results=dict(bindings=p.rows)))
            files["responses/" + digest(raw)] = raw
            wires[key] = ["ok", digest(raw)]
        layouts[layout] = dict(image={k: "2" * 64 for k in images}, wires=wires)
    arms = {k: dict(revision="a" * 40, binary="3" * 64, layouts=layouts) for k in ["V8", "V9", "V9a"]}
    arms["main"] = dict(revision=sc.MAIN[0], binary=sc.MAIN[1], layouts=dict(legacy=layouts["legacy"]))
    files["initial/receipt.json"] = encode(dict(arms={k: arms[k] for k in ["V8", "V9"]}, inputs=sc.INPUTS))
    files["initial/report.json"] = encode(dict(receipt=digest(files["initial/receipt.json"])))
    parent = digest(files["initial/report.json"])
    record = dict(inputs=sc.INPUTS, arms=arms, baseline="V8", inherited_report=parent, legacy_only=["main"],
                  checker=sc.cap.pin(bundle.HERE / "scorecard.py"))
    files["receipt.json"] = encode(record)
    bodies = {k.split("/")[1]: v for k, v in files.items() if k.startswith("responses/")}
    outputs = bundle.contents(record, cases, bodies)
    report = sc.score(cases, outputs, digest(files["receipt.json"]))
    files["report.json"] = encode(report)
    files["scorecard.tsv"] = bundle.table(report, cases)
    return files, parent


class Portable(unittest.TestCase):
    def test_extension_reconstructs_previous_replies_and_identity(self):
        cases = {"i-twice-fold": probes()["i-twice-fold"]}
        files, parent = example(cases)
        previous = sc.checker.parse(files["receipt.json"])
        record = sc.checker.parse(files["receipt.json"])
        record["previous_report"] = digest(files["report.json"])
        record["arms"]["V10"] = record["arms"]["V9a"]
        replies = {k.split("/")[1]: v for k, v in files.items() if k.startswith("responses/")}
        outputs = bundle.contents(record, cases, replies)
        with patch.object(sc, "PARENT", parent):
            sc.validate(record)
            good = sc.pinned_score(cases, outputs, encode(record))
            self.assertEqual(good["transitions"]["V9a/source -> V10/source"]["counts"], {"retained": 1})
            outputs["V10/source"]["i-twice-fold"] = [{}]
            different = sc.pinned_score(cases, outputs, encode(record))
            self.assertEqual(different["transitions"]["V9a/source -> V10/source"]["counts"], {"new": 1})
            record["arms"]["V8"]["binary"] = "b" * 64
            with self.assertRaises(ValueError):
                sc.pinned_score(cases, outputs, encode(record))
            record["arms"]["V8"] = previous["arms"]["V8"]
            outputs["V9/source"]["i-twice-fold"] = [{}]
            with self.assertRaises(ValueError):
                sc.pinned_score(cases, outputs, encode(record))

    def test_deterministic_and_tamper_evident(self):
        cases = {"i-twice-fold": probes()["i-twice-fold"]}
        files, parent = example(cases)
        raw = bundle.archive(files)
        self.assertEqual(raw, bundle.archive(dict(reversed(list(files.items())))))
        with patch.object(sc, "PARENT", parent), patch.object(bundle, "probes", return_value=cases):
            bundle.verify(raw, digest(raw))
            with self.assertRaises(ValueError):
                bundle.verify(raw, "0" * 64)
            response = next(k for k in files if k.startswith("responses/"))
            for member in (response, "scorecard.tsv", "report.json", "inputs/source.nt", "initial/report.json"):
                changed = bundle.archive({**files, member: files[member] + b" "})
                with self.assertRaises(ValueError):
                    bundle.verify(changed, digest(changed))
            extra = bundle.archive({**files, "unexpected": b"unauthorized"})
            with self.assertRaises(ValueError):
                bundle.verify(extra, digest(extra))
