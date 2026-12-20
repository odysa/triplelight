"""Pure-Python checks for the synthetic OPTIONAL fixture."""
from collections import Counter
import json
import unittest
from unittest.mock import patch

if __package__:
    from . import optional
else:
    import optional


class Fixture(unittest.TestCase):
    def test_graph_and_joins(self):
        n = 601
        triples = list(optional.graph(n))
        self.assertEqual(len(set(triples)), len(triples))
        data = {name: list(rows) for name, _, _, rows in optional.cases(n)}
        self.assertEqual(data["control"], data["bound"])
        self.assertEqual(data["sparse"], data["guarded"])
        self.assertEqual(data["sparse"][:2], [("r0", "k0", 0), ("r1", "k0", None)])
        self.assertEqual(data["nested"][:4], [
            ("r0", "k0", 0, "r0"), ("r1", "k0", 0, "r0"),
            ("r1", "k0", 1, "r1"), ("r1", "k0", 2, "r2")])
        self.assertEqual(len(data["mixed"]), 2 * n + 202)
        self.assertEqual(Counter(data["mixed"])[("all", "r4", "k0")], 2)
        self.assertEqual(len(data["standalone"]), 8 * 121)
        self.assertEqual(len(data["adjacent"]), 200 + 600 + 800 + 1)
        # Check the product of the graph's independent degrees per row.
        bs = Counter(s for s, p, o in triples if p == "b")
        cs = Counter(s for s, p, o in triples if p == "c")
        got = Counter((r, k) for r, k, _, _ in data["fused"])
        for r, k in data["control"]:
            self.assertEqual(got[r, k], max(bs[r], 1) * max(cs[k], 1))

    def test_pressure_requires_a_small_input_and_an_oversized_product(self):
        optional.validate_pressure(20000, [4, 16, 64])
        for copies in ([], [0], [-1], [4, 4], [16, 4], [1], [4, 65536]):
            with self.subTest(copies=copies), self.assertRaises(ValueError):
                optional.validate_pressure(20000, copies)

    def test_verify_modes(self):
        info = {"dataset": {"manifest_sha256": "store"}, "answers": {
            "q": {"query_sha256": "query", "bag": [1, "typed"]}}}
        report = {"manifest_sha256": "store", "query_sha256": {"q": "query"},
                  "queries": {"q": {"answer": [1, "typed"]}}}
        optional.verify_modes(info, report)
        report["queries"]["q"]["answer"][0] = 2
        with self.assertRaisesRegex(RuntimeError, "typed oracle"):
            optional.verify_modes(info, report)
        report["query_sha256"]["q"] = "different"
        with self.assertRaisesRegex(RuntimeError, "different inputs"):
            optional.verify_modes(info, report)

    def test_typed_oracle_and_order(self):
        self.assertEqual(optional.term(1)["value"], "01")
        rows = [(1,), (1,), (None,)]
        bag = optional.expected(["x"], rows)
        self.assertNotEqual(bag, optional.expected(["x"], rows[1:]))
        body = json.dumps({"head": {"vars": ["x"]}, "results": {"bindings": [
            {"x": optional.term(1)}, {}, {"x": optional.term(1)}]}})
        oracle = {"bag": bag, "empty": optional.expected(["x"], [])}
        self.assertEqual(optional.canonical(body, False), bag)
        with patch.object(optional, "request", return_value=body), patch.object(
            optional, "measure", return_value={"rows_sha256": [3, "changed"]}
        ):
            with self.assertRaisesRegex(RuntimeError, "unstable"):
                optional.check_case("", "", oracle, 1)


if __name__ == "__main__":
    unittest.main()
