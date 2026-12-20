"""Check the synthetic DISTINCT oracle without an engine or a dataset download."""
import hashlib
import io
from pathlib import Path
import tempfile
import unittest

if __package__:
    from . import distinct_tuples as fixture
else:
    import distinct_tuples as fixture


class DistinctTuplesTests(unittest.TestCase):
    def test_unique_source_and_wrapping_domains(self):
        for size in [17, 100, 8711]:
            out = io.BytesIO()
            sha, triples, groups, combinations = fixture.graph(out, size)
            self.assertEqual(sha, hashlib.sha256(out.getvalue()).hexdigest())
            self.assertEqual(triples, 3 * size + min(size, 4096))
            self.assertEqual(triples, len(set(out.getvalue().splitlines())))
            self.assertEqual(len(groups), min(size, 512))
            self.assertEqual(sum(groups.values()), size)
            self.assertEqual(len(combinations), min(size, 8704))
            self.assertEqual(groups[0, 0], 1 + (size - 1) // 512)
            self.assertEqual(fixture.graph(io.BytesIO(), size)[0], sha)

    def test_expected_results_cover_the_suite(self):
        size = 129
        _, triples, groups, combinations = fixture.graph(io.BytesIO(), size)
        with tempfile.TemporaryDirectory() as work:
            suite = Path(work) / "queries"
            answers = fixture.queries(suite, size, triples, groups, combinations, True)
            self.assertEqual(set(answers), {q.stem for q in suite.glob("*.rq")})
        self.assertEqual(answers["flat"], answers["materialized"])
        self.assertEqual(answers["complete"], answers["complete-all"])
        self.assertEqual(answers["partial-all"][0], size)
        self.assertEqual(answers["sparse"][0], size)
        self.assertEqual(answers["singleton"][0], 17)
        self.assertNotEqual(answers["singleton"], answers["repeated"])

    def test_optional_groups_preserve_existing_queries(self):
        size = 8741
        _, triples, groups, combinations = fixture.graph(io.BytesIO(), size)
        with tempfile.TemporaryDirectory() as work:
            default = Path(work) / "base"
            extra = Path(work) / "extra"
            base = fixture.queries(default, size, triples, groups, combinations)
            answers = fixture.queries(extra, size, triples, groups, combinations, group_controls=True)
            for name, digest in base.items():
                self.assertEqual(answers[name], digest)
                self.assertEqual((default / f"{name}.rq").read_bytes(), (extra / f"{name}.rq").read_bytes())
        self.assertEqual(answers["groups-sparse"][0], 1088)
        self.assertEqual(answers["groups-values"][0], 1088)
        self.assertEqual(answers["singleton-sparse"], answers["singleton"])

    def test_reject_mismatched_bags_and_missing_queries(self):
        expected = {"a": [1, "ab"], "b": [2, "cd"]}
        measured = {name: {"answer": pair} for name, pair in expected.items()}
        report = {"queries": measured}
        fixture.check(expected, report)
        for wrong in [[0, "ab"], [1, "ef"]]:
            measured["a"]["answer"] = wrong
            with self.assertRaises(ValueError):
                fixture.check(expected, report)
        del measured["a"]
        with self.assertRaises(ValueError):
            fixture.check(expected, report)


if __name__ == "__main__":
    unittest.main()
