"""Run with python3 bench/vldb/admission/updates_test.py."""
import collections
import json
from pathlib import Path
import tempfile
import unittest

from cases import binding, oracle
from updates import CLUSTER, PAGE, answer, checked_run, generate, inclusive, offsets, patch


class UpdateTest(unittest.TestCase):
    def test_physical_pages_with_dictionary_offset(self):
        first = (1 << 60) + 72
        for pages in (0, 1, 8, 32, 64):
            for width in (1, CLUSTER):
                indices = offsets(first, 400_000, pages, width)
                self.assertEqual(len(set(indices)), pages * width)
                self.assertTrue(all(0 <= i < 400_000 for i in indices))
                counts = collections.Counter((first + i) // PAGE for i in indices)
                self.assertEqual(list(counts.values()), [width] * pages)
        with self.assertRaises(ValueError):
            offsets(first, PAGE, 2, 1)

    def test_oracle_matches_replaying_sparql_edges_as_a_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.nt"
            generate(path, 2 * PAGE)
            before = oracle(path)[0]["pair"]
            self.assertEqual(patch(before, []), ("", before))
            edits = offsets(72, 2 * PAGE, 2, CLUSTER)
            update, after = patch(before, edits)
            deletions, insertions = update.split("}; INSERT DATA {\n")
            removed = set(deletions.splitlines()[1:])
            added = set(insertions.splitlines()[:-1])
            triples = set(path.read_text().splitlines())
            self.assertEqual(len(removed & triples), len(edits))
            self.assertEqual(len(added - triples), len(edits))
            path.write_text("\n".join(sorted((triples - removed) | added)) + "\n")
            self.assertEqual(oracle(path)[0]["pair"], after)
            self.assertNotEqual(answer(before), answer(after))

    def test_every_answer_and_operation_count_is_checked(self):
        def sample(phase, value):
            body = dict(head={"vars": ["k", "n", "total", "avg"]},
                        results={"bindings": [binding(1, 1, value)]})
            return f"{phase}\t3000000\t1\t{json.dumps(body)}"

        rows = [sample("base", 1)] * 3 + ["update\t2000000\t2\ttrue",
                sample("request", 2), sample("held", 1), sample("latest", 2)]

        def check(data):
            return checked_run("\n".join(data), answer({1: [1, 1]}), {1: [1, 2]}, 1, [0])

        run = check(rows)
        self.assertEqual(inclusive(run)[0]["ms"], 5)
        self.assertEqual(run["request"][0]["ms"], 3)
        for index, bad in [(3, "update\t1\t1\ttrue"), (3, "update\t1\t2\tfalse"),
                           (4, rows[4].replace("#integer", "#string")),
                           (5, sample("held", 2)), (6, sample("latest", 1))]:
            with self.assertRaises(RuntimeError):
                check(rows[:index] + [bad] + rows[index + 1:])
        with self.assertRaises(ValueError):
            check(rows[:-1])


if __name__ == "__main__":
    unittest.main()
