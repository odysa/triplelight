"""Independent small traces and boundary checks for the sign-index projection."""
import json
import unittest

from .index_capture import DIRECTORY
from .index_counter import verify as pilot
from .index_locality import lru, trace, valid_classes
from .sign_index import CONTROLS, estimate


class SignIndexModel(unittest.TestCase):
    def test_every_bitmap_and_tail_boundary(self):
        for n in (0, 1, 2, 31, 32, 33, 63, 64, 65, 1024, 4095, 4096, 4097):
            for split in (0, n//2, n//2+int(n > 0), n):
                weights = (1,)*split + (-1,)*(n-split)
                for arm, control in CONTROLS.items():
                    plan, observed = estimate(weights, arm)
                    same, baseline = estimate(weights, control)
                    self.assertEqual(plan, same)
                    k = plan.labels
                    self.assertLessEqual(observed["selected_labels"], min(max(k-1, 0), plan.marks))
                    if arm.startswith("list"):
                        self.assertEqual(observed["total"]-baseline["total"], min(k, 31*n//32))
                    else:
                        self.assertEqual(observed["answers"], n)
                        self.assertEqual(baseline["total"]-observed["total"], k-3*(k//32))
                        self.assertGreaterEqual(32*(baseline["total"]-observed["total"]), 29*k)

    def test_no_free_read_modify_write(self):
        weights = (1, -1)*16
        self.assertEqual(estimate(weights, "minority")[1]["total"], 146)
        self.assertEqual(estimate(weights, "list")[1]["total"], 177)
        self.assertEqual(estimate(weights, "bitmap")[1]["total"], 117)

    def test_trace_counts_front_and_tail_independently(self):
        # Two labels fit in the partial bitmap. Only row 0 is selected.
        layout = [[0, 0, 1, 2], [3, 3, 4, 5]]
        refs = trace((1, -1), [[0], [1]], layout, [6, 7], "bitmap")
        self.assertEqual(refs, [6, 0, 2, 7, 3, 5, 5, 0, 2, 3, 5, 5, 0, 1])
        self.assertEqual(valid_classes(layout, [6, 7]), 8)
        with self.assertRaises(ValueError):
            valid_classes(layout, [7, 6])

    def test_lru_reuses_the_first_pass_resident_set(self):
        refs = [1, 2, 1, 3, 2]
        self.assertEqual(lru(refs, 2), [4, 3])
        self.assertEqual(lru(refs, 3), [3, 0])

    def test_the_counter_pilot_does_not_contribute_measurements(self):
        failed = json.loads((DIRECTORY / "counter-pilot.json").read_bytes())
        self.assertEqual(pilot(failed)["accepted"], 0)
        with self.assertRaises(ValueError):
            pilot(failed | dict(accepted=31))
