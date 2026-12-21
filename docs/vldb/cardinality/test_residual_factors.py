"""Independent residual formulas and counterexamples to unsafe simplification."""
from copy import deepcopy
import unittest

from . import java, residual_factors
from audit_pack import parse


class StructuralFactors(unittest.TestCase):
    def test_exhaustive_universes(self):
        controls = parse((java.EVIDENCE / "factors.json").read_bytes())
        result = residual_factors.verify()
        self.assertEqual(result, controls["cases"])
        self.assertEqual(set(result), set(controls["source"]))
        self.assertEqual(sum(v["examples"] for v in result.values()), 5120)
        for entry in result.values():
            self.assertGreater(entry["mutation_differences"], 0)
            self.assertNotEqual(entry["witness"]["expected"], entry["witness"]["mutation"])

    def test_projection_equality_not_substitution(self):
        _, main, groups = residual_factors.FORMS[1]
        original = residual_factors.shape(main, groups)
        fresh = deepcopy(groups)
        fresh[1][0] = ("?s", "repeat", "?fresh")
        self.assertNotEqual(original, residual_factors.shape(main, fresh))
        self.assertNotEqual(original, residual_factors.shape(main, [groups[0] + groups[1], groups[2]]))
        graph = residual_factors.UNIVERSES[residual_factors.repeated]
        good, wrong = residual_factors.repeated(residual_factors.Relation(graph))
        self.assertEqual(good, residual_factors.fixtures.solve(graph, main, groups))
        self.assertEqual(wrong, residual_factors.fixtures.solve(graph, main, fresh))

    def test_square_includes_equal_and_swapped_roles(self):
        relation = residual_factors.Relation([("u", "type", "A"), ("u", "left", "x"), ("u", "right", "x"),
                                              ("v", "type", "A"), ("v", "left", "x"), ("v", "right", "x")])
        self.assertEqual(residual_factors.square(relation), (4, 2))

    def test_optional_path_preserves_an_empty_second_class(self):
        graph = [("u", "type", "A"), ("u", "value", "x")]
        self.assertEqual(residual_factors.optional_path(residual_factors.Relation(graph))[0], 0)
        graph.extend([("v", "type", "B"), ("w", "type", "B"), ("v", "step", "u"), ("u", "back", "u")])
        self.assertEqual(residual_factors.optional_path(residual_factors.Relation(graph)), (2, 1))
