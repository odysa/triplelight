"""Negative controls for the archive intersection and separate syntax census."""
import json
import unittest

from .path_pressure import Archive, ROOT, category, classify, eligible_subsets, report, trials


class FrozenPressure(unittest.TestCase):
    def test_cohort_and_inputs(self):
        path = ROOT/"runtime-accounting/stream/path-pressure.json"
        observed = report()
        self.assertEqual(observed, json.loads(path.read_bytes()))
        self.assertEqual(observed["all"]["case"], dict(blank=1, independent_over=3,
                          independent_typed=6, index_over=31, unresolved=33))
        self.assertEqual(observed["all"]["event"].get("eligible", 0), 0)
        self.assertEqual(observed["five_repeated_sweeps"], 370)
        self.assertEqual(observed["cross"]["simple_both/absent"], 4)
        self.assertEqual(observed["trials"]["extensions_http"]["verified_labels"], 4)
        self.assertTrue(observed["trials"]["v3_ids"]["wider"])

    def test_presence_is_not_activation(self):
        shape = dict(sites=["star/fixed", "star/both"])
        self.assertEqual(category(shape, []), ("simple_both", "absent"))
        rejected = dict(strategy="observe", eligible=False, reason="fixed")
        self.assertEqual(category(shape, [rejected]), ("simple_both", "fixed"))
        active = dict(strategy="observe", eligible=True)
        self.assertEqual(category(shape, [active]), ("simple_both", "eligible"))
        self.assertEqual(category(dict(sites=["optional/both"]), []), ("other_both", "absent"))
        with self.assertRaises(ValueError):
            category(shape, [active, rejected])

    def test_no_implicit_credit_from_a_product_factor(self):
        source = Archive()
        rows, _, typed = classify(source)
        unresolved, split, fixed = eligible_subsets(rows)
        self.assertEqual((len(unresolved), len(split), len(fixed)), (33, 20, 17))
        self.assertEqual(sum(v["large_zero"] for v in split.values()), 7)
        self.assertTrue(all(r["event"] == "absent" for r in split.values()))
        changed = {key:[n, "f"*64] for key, (n, _) in typed.items()}
        with self.assertRaisesRegex(ValueError, "typed answer"):
            trials(source, rows, changed)


if __name__ == "__main__":
    unittest.main()
