"""Small checks for the value-study source and reference contracts."""
from contextlib import redirect_stdout
import gzip
from io import BytesIO, StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from generators import freeze_watdiv, lubm
from inputs import CAPTURED, FIXTURES, digest, texts
from prep import MANIFEST, check_answers, check_source, expected_answers, verify_receipt


class Preparation(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.enterContext(redirect_stdout(StringIO()))

    def test_corpus(self):
        fixtures = MANIFEST["fixtures"]
        self.assertEqual(set(fixtures), set(CAPTURED) | set(FIXTURES))
        self.assertEqual(sum(len(expected_answers(s, texts(s))) for s in fixtures), 84)
        queries = texts("bsbm")
        with self.assertRaisesRegex(ValueError, "order"):
            expected_answers("bsbm", dict(reversed(list(queries.items()))))
        queries[next(iter(queries))] += " "
        with self.assertRaisesRegex(ValueError, "text"):
            expected_answers("bsbm", queries)

    def test_source_same_length_mutation(self):
        path = self.root / "data.nt"
        path.write_bytes(b"a\nb\n")
        spec = dict(lines=2, source_bytes=4, source=digest(path.read_bytes()))
        check_source(path, spec)
        path.write_bytes(b"b\na\n")
        with self.assertRaisesRegex(ValueError, "differs"):
            check_source(path, spec)

    def test_receipt_and_replay(self):
        suite = "watdiv"
        spec = MANIFEST["fixtures"][suite]
        rows = expected_answers(suite, texts(suite))
        row, = rows
        ref = dict(query=row["query_sha256"], status="ok", wire=row["wire_sha256"],
                   typed=[int(row["rows"]), row["typed_sha256"]])
        plan = dict(spec, suite=suite, order=[row["key"]], references={row["key"]: ref})
        path = self.root / "watdiv.json.gz"

        def check():
            path.write_bytes(gzip.compress(json.dumps({"plan": plan}).encode()))
            verify_receipt(path, suite, spec, rows)

        check()
        plan["source"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "source"):
            check()
        plan["source"] = spec["source"]
        ref["wire"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "wire"):
            check()
        check_answers(suite, plan["references"], plan["distinct"], spec, rows, False)
        ref["typed"][0] += 1
        with self.assertRaisesRegex(ValueError, "typed"):
            check_answers(suite, plan["references"], plan["distinct"], spec, rows, False)
        ref["status"] = "timeout"
        with self.assertRaisesRegex(ValueError, "timeout"):
            check()

    def test_uba_numeric_order_and_local_header(self):
        names = ["University1_2.owl", "University1_10.owl", "University10_0.owl"]
        for name in reversed(names):
            (self.root / ("u\\" + name)).touch()
        output = self.root / "test.nt"
        with patch("subprocess.run"), patch("subprocess.Popen") as process:
            riot = process.return_value.__enter__.return_value
            riot.stdout = BytesIO(b'<file:///a/b%20c/University1_2.owl> <urn:p> <urn:o> .\n'
                                  b'<urn:s> <urn:p> <urn:o> .\n')
            riot.wait.return_value = 0
            lubm(self.root, output, dict(universities=11, owl_files=3), "cp")
        self.assertEqual(process.call_args.args[0][-3:], names)
        self.assertEqual(output.read_bytes(), b'<file:///lubm/University1_2.owl> <urn:p> <urn:o> .\n'
                                             b'<urn:s> <urn:p> <urn:o> .\n')

    def test_watdiv_clocks(self):
        model = ("static_cast<unsigned> (time(0))\nsrand (time(NULL))\n" +
                 "boost::gregorian::to_iso_extended_string(cur_date)\n" * 2)
        pinned = freeze_watdiv(model, 42, "2026-12-25")
        self.assertEqual(pinned.count("42"), 2)
        self.assertEqual(pinned.count("2026-12-25"), 2)
        with self.assertRaisesRegex(ValueError, "pattern"):
            freeze_watdiv(model + model, 42, "2026-12-25")


if __name__ == "__main__":
    unittest.main()
