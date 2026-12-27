"""Independent counts from serialized triples and checks against altered files."""
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate as g


class SparsePanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = g.generate()
        cls.plan = json.loads(cls.files["plan.json"])

    def test_serialized_intersections(self):
        series = [[] for _ in range(27)]
        row = re.compile(rb'<urn:sp([0-9]{3})> <urn:p> "([1-9][0-9]*)"\^\^'
                         rb'<http://www\.w3\.org/2001/XMLSchema#integer> \.\n')
        for line in BytesIO(self.files["graph.nt"]):
            match = row.fullmatch(line)
            self.assertIsNotNone(match)
            index, value = map(int, match.groups())
            self.assertTrue(not series[index] or value > series[index][-1])
            series[index].append(value)
        self.assertEqual(list(map(len, series)), [2048] * 26 + [127])
        self.assertEqual(len(self.files["graph.nt"]), 3947080)
        self.assertEqual(series[10:12], series[12:14])  # rare and defeat at this size
        self.assertEqual(len(self.plan["order"]), 15)
        self.assertEqual(len({self.files[q + ".rq"] for q in self.plan["order"]}), 15)
        expected = json.loads(self.files["expected.json"])
        for label, reference in zip(self.plan["order"], g.ARQ, strict=True):
            text = self.files[label + ".rq"]
            ids = [int(i) for i in re.findall(rb"<urn:sp(\d{3})> <urn:p> \?v \.", text)]
            self.assertEqual(len(ids), 3 if label == "q-three" else 2)
            frequency = Counter(n for i in ids for n in series[i])
            common = sum(v == len(ids) for v in frequency.values())
            self.assertEqual(common, reference, label)
            self.assertEqual(expected[label], g.answer(common), label)
        self.assertEqual(g.ARQ.count(0), 2)

    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "panel"
            g.write(out, self.files)
            g.check(out, self.files)
            self.assertEqual(len(list(out.iterdir())), 18)
            with self.assertRaises(FileExistsError):
                g.write(out, self.files)
            path = out / "q-small.rq"
            path.write_bytes(path.read_bytes().replace(b"?n", b"?m"))
            with self.assertRaises(ValueError):
                g.check(out, self.files)

    def test_exact_answers(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            for name, record in json.loads(self.files["expected.json"]).items():
                (out / (name + ".json")).write_text(json.dumps(record, indent=1))
            g.check_answers(out, self.files)
            example = out / "q-gap.json"
            encoded = g.canonical(g.answer(0))
            for altered in (encoded.replace(b"#integer", b"#int"), encoded.replace(b'"0"', b'"00"'),
                            encoded.replace(b'"0"', b'0'), encoded.replace(b'"n":', b'"n":{},"n":'),
                            encoded.replace(b'"n"', b'"other"'), g.canonical(g.answer(1)),
                            b'{"head":{"vars":["n"]},"results":{"bindings":[]}}', b"x" * 16385):
                example.write_bytes(altered)
                with self.assertRaises(ValueError):
                    g.check_answers(out, self.files)
            example.unlink()
            with self.assertRaises(ValueError):
                g.check_answers(out, self.files)


if __name__ == "__main__":
    unittest.main(verbosity=2)
