"""Grammar, bag algebra and evidence separation for the path-first diagnostic."""

from collections import Counter
from contextlib import nullcontext
from itertools import product
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from bench.vldb.wdbench import blank_sensitivity as alt
from prepare import Case


def case(body):
    return Case("c2rpqs", 1, b"SELECT * WHERE { " + body + b" }")


class PathFirst(unittest.TestCase):
    def test_scope(self):
        bgp = b"?x1 <urn:p> ?x2 . <urn:c> <urn:r> ?x3 . "
        for step in (b"<urn:s>", b"(<urn:s>)*"):
            for suffix in (b"*", b"+"):
                path = b"?x1 (" + step + b"/(<urn:t>)" + suffix + b") <urn:end> ."
                original = case(bgp + path)
                moved = alt.path_first(original)
                self.assertEqual(moved.variables, original.variables)
                self.assertEqual(moved.query, case(b"{ SELECT * WHERE { " + path + b" } } " + bgp.rstrip()).query)
        valid = b"?x1 (<urn:p>/(<urn:q>)*) <urn:o> ."
        for pattern in (b"OPTIONAL { " + bgp + b"} " + valid, bgp + valid + b" FILTER(true)",
                        bgp + valid.replace(b"<urn:o>", b"?x4"), valid, bgp + valid + b" " + valid,
                        bgp + valid.replace(b"?x1", b"?x2"), bgp + bgp + valid):
            with self.assertRaisesRegex(ValueError, "out-of-scope"):
                alt.path_first(case(pattern))

    def test_hidden_intermediates_are_bag_projected(self):
        # All binary BGP/path relations over two sources, two objects and two hidden intermediates.
        pairs = list(product(("iri", "blank"), (0, 1)))
        relations = [[row for i, row in enumerate(pairs) if (mask >> i) & 1] for mask in range(16)]
        for bgp, path in product(relations, repeat=2):
            original = Counter((s, value) for s, value in bgp for x, hidden in path if x == s)
            path_projected = Counter(x for x, hidden in path)
            moved = Counter({(s, value): path_projected[s] for s, value in bgp})
            self.assertEqual(original, moved)
            if path == pairs and bgp == pairs:
                self.assertEqual(moved["blank", 0], 2)

    def test_disagreement_and_unpaired_failures(self):
        a, b = [1, "a" * 64], [1, "b" * 64]
        base = dict(controls={"c": "ok"}, answers=dict(u=a, v=a, w=a),
                    outcomes=dict(u="ok", v="ok", w="ok", x="timeout", y="unsupported_bnode"))
        observed = dict(path_first={
            "u": dict(status="ok", typed=a), "v": dict(status="ok", typed=b),
            "w": dict(status="timeout"), "x": dict(status="ok", typed=b), "y": dict(status="timeout")
        })
        compared = alt.compare(observed, base)
        self.assertEqual(compared["counts"], dict(agree=1, disagree=1, original_only=1, path_first_only=1, neither=1))
        self.assertEqual(compared["cases"]["v"]["original_typed"], a)
        self.assertEqual(compared["cases"]["v"]["path_first_typed"], b)
        self.assertNotIn("answers", compared)

    @unittest.skipUnless(os.environ.get("WDBENCH"), "requires pinned private Queries/")
    def test_registered_ledger_without_graph(self):
        source = Path(os.environ["WDBENCH"])
        plan, selected = alt.registered(source)
        self.assertEqual(len(selected), 17)
        self.assertEqual(sum(v["rows"] for v in plan["targets"].values()), 328318)
        for c in selected:
            self.assertNotEqual(plan["original_sha256"][c.key], plan["path_first_sha256"][c.key])

        def observation(worker, item, registration):
            sample = dict(case=item.key, status="timeout", start=1, jena_ns=1, wall_ns=1)
            if item.key in registration["controls"]:
                bag = registration["controls"][item.key]
                sample.update(status="ok", bytes=100, jena_rows=bag[0], typed=bag)
            return sample

        with TemporaryDirectory() as folder:
            output = Path(folder) / "alternate"
            args = SimpleNamespace(source=source, java=None, output=output)
            with patch.object(alt.primary, "runtime", return_value={}), patch.object(alt.primary, "check_runtime"), \
                    patch.object(alt, "session", return_value=nullcontext()), \
                    patch.object(alt.primary, "observe", side_effect=observation):
                alt.collect(args)
                result = alt.replay(source, output)
                self.assertEqual(result["coverage"], {"timeout": 14})
                self.assertNotIn("answers", result)
                self.assertFalse((output / "reference.json").exists())
                ledger = output / "samples.jsonl"
                rows = [json.loads(line) for line in ledger.read_text().splitlines()]
                rows[0]["evaluated_sha256"] = plan["original_sha256"][rows[0]["case"]]
                ledger.write_text("".join(json.dumps(row) + "\n" for row in rows))
                with self.assertRaisesRegex(ValueError, "wrong query"):
                    alt.replay(source, output)


if __name__ == "__main__":
    unittest.main()
