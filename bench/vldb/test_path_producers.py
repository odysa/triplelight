"""Cross-check the generated relation and pressure error classification."""
from collections import Counter
import io
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

if __package__:
    from . import path_producers as pp
else:
    import path_producers as pp


class Producers(unittest.TestCase):
    def test_cardinalities_and_fixed_predicate_orientations(self):
        graph = pp.graph(96, 8)
        self.assertEqual(len(graph), 3193)
        rows = {k: r["results"]["bindings"] for k, _, r in pp.cases(graph)}
        self.assertEqual({k: len(v) for k, v in rows.items()}, {
            "edge_probe": 1, "edge": 12, "edge_all": 768, "pair": 12, "pair_all": 768,
            "inverse": 12, "hidden": 12, "three": 12, "after": 12,
            "product": 1152, "product_inverse": 1152, "product_hidden": 1152,
            "product_miss": 0, "constant": 1152, "repeat": 1152, "prior": 1152,
        })
        for key in ("pair", "inverse", "three", "after"):
            self.assertCountEqual(rows[key], rows["edge"])
        def answer(key):
            return Counter(tuple(r[c]["value"] for c in sorted(r)) for r in rows[key])
        self.assertEqual(answer("product"), answer("product_inverse"))
        self.assertEqual(answer("prior"), answer("repeat"))
        self.assertEqual(answer("constant"), answer("repeat"))
        self.assertEqual(set(answer("product_hidden").values()), {2})

    def test_uneven_groups_and_distinct_path_witnesses(self):
        graph = pp.graph(17, 3)
        rows = {k: r["results"]["bindings"] for k, _, r in pp.cases(graph)}
        self.assertCountEqual(rows["hidden"], [{"i": pp.iri(i)} for i in ("i0", "i0", "i16", "i16")])
        wanted = [(pp.NS + f"i{i}", pp.NS + f"i{j}", pp.NS + f"x{j}_{k}")
                  for i in range(17) for j in (0, 16) for k in (0, 1)]
        actual = [tuple(row[var]["value"] for var in "ijx") for row in rows["product"]]
        self.assertCountEqual(actual, wanted)

    def test_required_plan_is_checked_per_query(self):
        labels = {
            "edge_probe": "strategy=path-probe", "edge": "strategy=path-scan",
            "edge_all": "access=path-membership", "pair": "access=path-membership",
            "product": "access=path-membership", "repeat": "path_selection=late",
        }
        results = {key: {"plan": [label]} for key, label in labels.items()}
        pp.check_coverage(results)
        results["product"]["plan"] = ["path_selection=late"]
        with self.assertRaisesRegex(RuntimeError, "product"):
            pp.check_coverage(results)

    def test_refused_product_requires_a_memory_error(self):
        def attempt(code, payload):
            error = urllib.error.HTTPError("http://example.invalid", code, "", {}, io.BytesIO(payload))
            with tempfile.TemporaryFile() as trace, patch("urllib.request.urlopen", side_effect=error):
                return pp.request("http://example.invalid", b"synthetic", trace)

        body = b"query needs more memory than its budget"
        self.assertEqual(attempt(503, body)["status"], 503)
        with self.assertRaises(urllib.error.HTTPError):
            attempt(503, b"timeout")
        with self.assertRaises(urllib.error.HTTPError):
            attempt(500, body)


if __name__ == "__main__":
    unittest.main()
