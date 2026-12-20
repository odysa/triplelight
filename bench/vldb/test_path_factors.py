"""Hand-count both directions of the disjoint product and its controls."""
import unittest

if __package__:
    from . import path_factors as factors
    from .path_membership import iri
else:
    import path_factors as factors
    from path_membership import iri


class FactorChecks(unittest.TestCase):
    def test_duplicates_zeros_and_order(self):
        rows = {k: r["results"]["bindings"] for k, _, r in factors.cases(factors.graph(32))}
        full = [dict(i=iri(f"i{i}"), x=iri(f"x{i}"), y=iri(f"y{j}"), u=iri(f"u{u}"))
                for i, j in [(0, 0), (0, 1), (1, 1)] for u in range(32)]
        self.assertCountEqual(rows["star"], full)
        self.assertCountEqual(rows["wide"], full)
        self.assertCountEqual(rows["outer"], [r for r in full if r["u"] != iri("u31")])
        self.assertCountEqual(rows["pair"], [dict(r, v=iri(f"v{u % 32}")) for u, r in enumerate(full)])
        self.assertCountEqual(rows["hidden"], [dict(i=r["i"], u=r["u"]) for r in full])
        self.assertEqual(rows["page"], [full[j] for j in (10, 11, 12)])
        for tag in ["absent", "blocked", "gate"]:
            self.assertEqual(rows[tag], [])
        self.assertCountEqual(rows["repeated"], full[::32])
        self.assertCountEqual(rows["shared"], [full[j] for j in (0, 33, 65)])
        for tag in ["hub", "broad"]:
            self.assertEqual(len(rows[tag]), 32)
        self.assertEqual(rows["single"], [dict(i=iri("l2"), x=iri("x2"), y=iri("t2"), u=iri("u0"))])
        self.assertEqual(len(rows), 14)


if __name__ == "__main__":
    unittest.main()
