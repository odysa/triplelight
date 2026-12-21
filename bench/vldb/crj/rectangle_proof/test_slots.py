import unittest

from .slot_checks import Grid, admission, regret, shuffled
from .rank_shapes import hubs, surplus
from .slots import POLICIES, Remap, Slots, safe_to_fill


class Admissions(unittest.TestCase):
    def test_completion_tree(self):
        self.assertGreater(admission(9)["stricter"], 100)
        self.assertTrue(safe_to_fill([3, 1, 1], 2, 5, 3))
        self.assertFalse(safe_to_fill([3, 1, 1], 2, 6, 3))
        self.assertFalse(safe_to_fill([1], 1, 4, 3))

    def test_no_future_dominance(self):
        results = regret()
        self.assertEqual(results["fill"]["missed"], 2)
        self.assertEqual(results["deficit"]["missed"], 3)
        self.assertEqual(results["deficit"]["grants"], [[1], [], []])

    def test_retirement_consumes_one_support_unit(self):
        model = Slots(6, "reset", width=2)
        for rank in (1, None, 2, 1, 2):
            model.consume(rank)
        self.assertEqual(model.resolve(), [])
        model.consume(2)
        self.assertEqual(model.resolve(), [2])
        with self.assertRaises(ValueError):
            model.consume(None)

    def test_old_proof_hides_the_new_owner_without_reset(self):
        for policy in POLICIES:
            model = Remap(6, policy, width=2, labels=(17, 18))
            for j, rank in enumerate((1, 2, 2, 2)):
                model.change(j, rank)
                model.flush(rank)
            for j in (0, 4, 5):
                model.mark(j, 17)
            self.assertEqual(model.successor(0, 17, {2}), 6)
            model.change(4, 3)
            model.flush(3)
            self.assertEqual(model.code(2), 1)
            self.assertGreaterEqual(model.slots()["slot_discarded"], 2)
            self.assertEqual(model.successor(0, 17, set()), 1)
            model.validate()

    def test_random_suffixes(self):
        result = shuffled(241, 2)
        self.assertEqual(result["resets"], result["denied"])
        self.assertGreater(result["discarded"], 0)

    def test_coverage_excludes_retired(self):
        model = Remap(7, "labels", width=1, labels=(17, 18, 17))
        for j in (0, 1, 2):
            model.mark(j, 17)
            if j != 1:
                model.mark(j, 18)
        model.change(0, None)
        model.change(3, 1)
        model.flush(1)
        model.change(4, 2)
        model.flush(2)
        result = model.slots()
        self.assertEqual([result["slot_" + k] for k in ("passive", "retired", "size")], [1, 1, 5])
        self.assertTrue(model.passive(2))
        self.assertFalse(model.passive(1))
        self.assertEqual(model.successor(0, 18, set()), 1)
        model.validate()

    def test_unavailable_slots(self):
        base = Grid(hubs(16, 4))
        for policy in POLICIES:
            self.assertTrue(base.measure(policy, width=2, deny=True)["slot_denied"])

    def test_mixed_discount(self):
        base = Grid(surplus(18, 5, 6, front=True, mixed=True))
        ordinary = base.measure("discount", width=3)
        multi = base.measure("labels", width=3)
        self.assertEqual(ordinary["slot_passive"], 0)
        self.assertEqual(multi["slot_passive"], 6)
        self.assertEqual(ordinary["events"], multi["events"])

    def test_rank_jump_crosses_passive_suffix_in_one_lookup(self):
        result = Grid(surplus(16, 4, 4)).measure("discount", width=3)
        self.assertEqual(result["slot_passive"], 4)
        self.assertEqual(result["rank_jumps"], 30)
        self.assertEqual(result["mask_queries"], 106)


if __name__ == "__main__":
    unittest.main()
