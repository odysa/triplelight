"""Pure Python checks. No commands are launched."""
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("probe", Path(__file__).with_name("probe.py"))
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class TestCases(unittest.TestCase):
    def test_registered(self):
        inputs = p.graphs()
        self.assertEqual([len(inputs[k]) for k in ("below", "far", "near")], [32767, 32768, 32768])
        for name in ("below", "far", "near"):
            self.assertEqual(p.nt(inputs[name]), p.nt(inputs["two"]))
            middle_end = inputs[name].index(b"\n", len(inputs[name]) // 2) + 1
            self.assertEqual(len(p.nt(inputs[name][:middle_end])), 0 if name == "near" else 1)
        for name, n in (("small", 835), ("expanded", 6547)):
            reference = p.nt(inputs[name])
            self.assertEqual(len(reference), n)
            shifted = [tuple("_:new" + x[2:] if x.startswith("_:") else x for x in triple)
                       for triple in reversed(reference)]
            self.assertTrue(p.match(reference, shifted)["pass"])

    def test_regression(self):
        expected = p.nt(p.graphs()["small"])
        bad = expected.copy()
        s, pred, obj = bad[1]
        self.assertEqual(obj, "_:A")
        bad[1] = s, pred, "_:other"
        outcome = p.match(expected, bad)
        self.assertFalse(outcome["pass"])
        self.assertEqual(outcome["single_merge_witnesses"], [
            {"source_blank": "_:A", "occurrence_groups": [
                [[2, "o"]], [[828, "s"], [829, "s"], [830, "s"], [831, "o"]]]}
        ])
        for broken in [bad[:-1], expected + expected[:1], expected[1:] + [expected[1]],
                       bad[:1] + [(s, pred, "_:B")] + bad[2:]]:
            outcome = p.match(expected, broken)
            self.assertFalse(outcome["pass"])
            self.assertEqual(outcome["single_merge_witnesses"], [])

    def test_strict(self):
        for malformed in [b'{"head":{},"head":{}}', b'{"head":NaN}', b'[]',
                          b'{"head":{"vars":["s","p","o"]},"results":{"bindings":[{}]}}']:
            with self.assertRaises(ValueError):
                p.srj(malformed)
        with self.assertRaises(ValueError):
            p.nt(b"_:x _:y _:z .\n")
        with self.assertRaises(ValueError):
            p.term({"type": "literal", "value": "x"})
        with self.assertRaises(ValueError):
            p.term({"type": "bnode", "value": "A", "lang": "en"})



    def test_protocol_without_subprocess(self):
        inputs = {"two": p.graphs()["two"]}
        design = p.plan(inputs, p.BINARY)
        data = p.nt(inputs["two"])

        def fake(argv, *, cwd, input, stdout, **unused):
            if argv[1] == "--version":
                stdout.write(b"oxigraph 0.5.14\n")
            elif argv[1] == "load":
                if "--file" in argv and "--format" in argv:
                    return SimpleNamespace(returncode=4)
                self.assertEqual(input, inputs["two"] if "--file" not in argv else None)
            elif argv[1] == "dump":
                stdout.write(inputs["two"])
            elif argv[1] == "query":
                def cell(word):
                    if word.startswith("<"):
                        return {"type": "uri", "value": word[1:-1]}
                    return {"type": "bnode", "value": word[2:]}

                rows = [dict(zip(p.VARS, map(cell, t), strict=True)) for t in data]
                if cwd.name.endswith("-file"):
                    rows[0]["o"]["value"] = "other"
                stdout.write(p.encode({"head": {"vars": p.VARS}, "results": {"bindings": rows}}))
            else:
                self.assertEqual(argv[1], "optimize")
            return SimpleNamespace(returncode=0)

        with TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            root = Path(tmp)
            p.put(root / "plan.json", p.encode(design))
            with patch.object(p.subprocess, "run", fake):
                report = p.process(root, design, inputs, Path("FAKE"))
            self.assertFalse(report["pass"])
            self.assertEqual((report["checks"], report["exact"]), (12, 6))
            self.assertEqual((report["failed_steps"], report["skipped_steps"]), (1, 5))
            p.put(root / "report.json", p.encode(report))
            receipt = p.inventory(root, design)
            self.assertEqual(report, p.process(root, design, inputs))
            (root / "raw/01-two-file/pre-nt.out").write_bytes(b"")
            self.assertNotEqual(receipt, p.inventory(root, design))
            self.assertNotEqual(report, p.process(root, design, inputs))


if __name__ == "__main__":
    unittest.main()
