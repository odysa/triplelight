"""CI tests over bundled data only. They do not invoke Maven, Java or other processes."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture
import identity as audit


class IdentityControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec, cls.cases = audit.assets()
        cls.answers, cls.summary = audit.verify_archive()
        cls.value = {
            row["name"]: row for row in map(audit.parse, audit.read(
                audit.ROOT / "record/value.jsonl").splitlines())
        }

    def test_graph_identity_and_query_spelling(self):
        for graph in ("raw", "escaped"):
            actual = Counter()
            lines = (audit.ROOT / "inputs" / (graph + ".nt")).read_text().splitlines()
            for s in lines:
                m = re.fullmatch(r'<urn:branch:s> <urn:branch:([pqm])> ("[^"]+")\^\^<([^>]+)> \.', s)
                self.assertIsNotNone(m)
                self.assertEqual(m[3], audit.XSD + "integer")
                actual[m[1], json.loads(m[2])] += 1
            self.assertEqual(actual, Counter([("p", "3"), ("q", "03"), ("m", "3"), ("m", "03")]))
        self.assertIn('"03"^^xsd:integer', self.cases["q027"]["query"])
        self.assertIn("h:s h:m 3", self.cases["q029"]["query"])

    def test_every_assigned_answer_and_change(self):
        self.assertEqual(len(self.answers), 252)
        self.assertFalse(self.summary["failures"])
        strict = self.summary["strict_discrepancies"]
        self.assertEqual(sum("-full/" in k for k in strict), 38)
        self.assertEqual(sum("-six/" in k for k in strict), 4)
        self.assertEqual(self.summary["changed"]["raw-six"], ["q027", "q029"])
        for g in ("escaped-full", "raw-full"):
            self.assertEqual(len(self.summary["changed"][g]), 19)
            self.assertEqual(self.summary["groups"]["term/" + g],
                             {"exact": 53, "other-supported-tie": 4})

    def test_terms_and_bag_multiplicity(self):
        item = self.cases["q035"]
        replies = self.value["raw-full"]["answers"]
        self.assertEqual(audit.grade(item, replies["q035"].encode())["status"], "different-bag")
        reduced = audit.parse(replies["q035"])
        reduced["results"]["bindings"].pop()
        self.assertEqual(audit.grade(item, audit.encode(reduced))["status"], "exact")
        reduced["results"]["bindings"][0]["v"]["value"] = "3"
        self.assertEqual(audit.grade(item, audit.encode(reduced))["status"], "different-bag")
        with self.assertRaises(ValueError):
            audit.parse(b'{"x":1,"x":2}')

    def test_winner_policy(self):
        raw = self.value["raw-full"]["answers"]["q053"]
        case = self.cases["q053"]
        self.assertEqual(audit.grade(case, raw.encode())["status"], "other-supported-tie")
        changed = audit.parse(raw)
        changed["results"]["bindings"][0]["mina"]["xml:lang"] = "es"
        self.assertEqual(audit.grade(case, audit.encode(changed))["status"], "outside-tie-set")

    def test_compact_group_cannot_hide_an_incomplete_answer(self):
        def inspect(group):
            return audit.inspect_group(group, audit.SIX, self.cases)

        group = deepcopy(self.value["raw-six"])
        group["stdout"] = group["stdout"].replace("q005 ok", "q005 timeout")
        observed = inspect(group)
        self.assertEqual(observed["q005"]["status"], "timeout")
        self.assertEqual(observed["q017"]["status"], "exact")
        for change in ("short", "graph", "ordinal", "length"):
            group = deepcopy(self.value["raw-six"])
            if change == "short":
                del group["answers"]["q017"]
            elif change == "graph":
                group["stdout"] = group["stdout"].replace("ready 4", "ready 5")
            elif change == "ordinal":
                group["stdout"] = group["stdout"].replace("q005 ", "q017 ")
            else:
                group["answers"]["q017"] += " "
            actual = inspect(group)
            self.assertEqual(len(actual), 6)
            self.assertEqual({r["status"] for r in actual.values()}, {"invalid-receipt"})

    def test_injected_replay_drift(self):
        altered = deepcopy(self.answers)
        altered["term", "raw-six", "q027"] = self.answers["value", "raw-six", "q027"]
        self.assertTrue(audit.assessment(altered, self.cases)["failures"])

    def test_independent_processes_and_encodings(self):
        for (model, panel, tag), result in self.answers.items():
            # Equality includes the archived row ordering and original JSON bytes.
            self.assertEqual(result, self.answers[model, "raw-full", tag])

    def test_replay_checks_external_pin_and_command_contract(self):
        env = {name: self.spec[name] for name in ("jars", "java", "commands", "timeout", "jdk_files")}
        env["environment"] = self.spec["env"]
        env["jdk"] = "21.0.1"
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for model in audit.MODELS:
                name = model + ".jsonl"
                audit.write(folder / name, audit.read(audit.ROOT / "record" / name))

            def reseal():
                (folder / "environment.json").write_bytes(audit.encode(env))
                files = {k: audit.digest(audit.read(folder / k))
                         for k in ("environment.json", "term.jsonl", "value.jsonl")}
                ledger = audit.encode(dict(inputs=audit.ASSETS, files=files))
                (folder / "ledger.json").write_bytes(ledger)
                return audit.digest(ledger)

            pin = reseal()
            observed = audit.fresh(folder, pin)
            self.assertEqual(observed["typed_changes"], [])
            self.assertEqual(observed["wire_changes"], [])
            self.assertTrue(observed["same_jdk_files"])
            with self.assertRaisesRegex(ValueError, "changed file"):
                audit.fresh(folder, "0" * 64)
            env["timeout"] += 1
            changed = reseal()
            with self.assertRaisesRegex(ValueError, "changed file"):
                audit.fresh(folder, pin)
            with self.assertRaisesRegex(ValueError, "command contract"):
                audit.fresh(folder, changed)

    def test_jdk_files(self):
        env = {name: self.spec[name] for name in ("jars", "java", "commands", "timeout")}
        env.update(environment=self.spec["env"], jdk="17", jdk_files=dict(self.spec["jdk_files"]))
        pins = env["jdk_files"]
        pins["lib/server/libjvm.so"] = pins.pop("lib/server/libjvm.dylib")
        audit.runtime_contract(env, self.spec)
        del pins["lib/modules"]
        with self.assertRaisesRegex(ValueError, "inventory"):
            audit.runtime_contract(env, self.spec)

    def test_original_invocations(self):
        self.assertEqual(len(self.spec["jars"]), 39)
        self.assertEqual(self.spec["timeout"], 300)
        for label, template in self.spec["commands"]:
            expanded = capture.command(template, Path("jdk"), "a.jar:b.jar")
            self.assertFalse(any("@" in k for k in expanded))
            self.assertIn("ActiveProcessorCount=1", " ".join(expanded))
            if label == "compile":
                self.assertIn("-proc:none", expanded)
                self.assertEqual(expanded[-1], "ArqAnswers.java")
            else:
                tags = audit.SIX if label.endswith("-six") else audit.FULL
                self.assertEqual(expanded[-len(tags):], [label + "/" + q + ".rq" for q in tags])
                self.assertIn("classes:a.jar:b.jar", expanded)


if __name__ == "__main__":
    unittest.main()
