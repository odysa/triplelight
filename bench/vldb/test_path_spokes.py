"""Check the independent multiplicities and adversarial sample controls."""
import unittest

if __package__:
    from . import path_spokes as spokes
    from .path_membership import iri
else:
    import path_spokes as spokes
    from path_membership import iri


class SpokeChecks(unittest.TestCase):
    def test_uneven_leaf_products(self):
        answers = {name: body for name, _, body in spokes.cases(spokes.graph(8))}
        rows = {name: body["results"]["bindings"] for name, body in answers.items()}
        pairs = [(1, 1), (1, 2), (2, 2), (3, 3)]
        full = [dict(i=iri(f"i{i:05}"), x=iri(f"x{x}"), a=iri(f"v{a}"), b=iri(f"v{b}"))
                for i, x in pairs for a in range(3) for b in range(2)]
        self.assertCountEqual(rows["poor"], full)
        self.assertEqual(rows["slice"], [dict(i=iri("i00001"), x=iri("x1"), a=iri("v1"), b=iri("v0"))])
        self.assertCountEqual(rows["jump"], [dict(r, z=iri(z)) for r in full for z in ("v0", "v1")])
        self.assertCountEqual(rows["inverse"], [dict(i=r["i"], x=r["x"], a=r["a"]) for r in full[::2]])
        self.assertCountEqual(rows["hidden"], [dict(i=r["i"], a=r["a"], b=r["b"]) for r in full])
        self.assertCountEqual(rows["center"], full[12:])
        self.assertCountEqual(rows["double"], [r for r in full if r["a"] == iri("v1")])
        self.assertCountEqual(rows["wide"], [dict(r, w=iri(w)) for r in full[:12] for w in ("w1", "w2")])
        self.assertCountEqual(rows["bound"], full[:12] * 2)
        self.assertIn("outside", answers["bound"]["head"]["vars"])
        self.assertEqual(rows["split"], [])
        self.assertEqual(rows["miss"], [])
        for k in ["broad", "hub"]:
            self.assertEqual(len(rows[k]), 8)
        self.assertEqual(len(rows), 13)


if __name__ == "__main__":
    unittest.main()
