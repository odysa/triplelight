"""Freeze the one-core physical and logical intervention matrix."""
from collections import Counter
import unittest

from project_matrix import COVER, CROSS, JOINT, LAYOUTS, PHYSICAL, check_joint, condition, schedule
from trials import controls


class ProjectMatrix(unittest.TestCase):
    def test_balanced_interfaces_and_separate_phases(self):
        jobs = list(schedule())
        self.assertEqual(len(jobs), len(set(jobs)))
        self.assertEqual(len(jobs), 46)
        self.assertEqual(Counter(j[2] for j in jobs), {"ids": 23, "http": 23})
        for split, layout, _, phase, cap, policies in jobs:
            if cap == 1:
                self.assertEqual(phase, "diagnostic")
            if phase == "cache":
                self.assertEqual(split, "cold")
                self.assertIn("--cache-pair", condition(split, phase))
            if split == "frames":
                self.assertIn(layout, LAYOUTS)
                self.assertEqual(policies, PHYSICAL)
            if split == "held":
                self.assertEqual(policies, COVER)
            for arm in policies:
                cfg = controls(arm)
                if arm in ("main", "disabled"):
                    self.assertTrue(all(not v for v in cfg.values()))
                if arm in JOINT:
                    strategy, frame = arm.split("+")
                    self.assertEqual(cfg, dict(controls(strategy), frame=frame))

    def test_ordered_cross_comparison_rejects_different_proofs(self):
        samples = {}
        for policy in JOINT:
            arm, frame = policy.split("+")
            enabled = frame == "project-carry"
            batch = dict.fromkeys(CROSS, 1)
            batch.update(strategy=arm, fallback=False, seeks=2 - int(enabled),
                         frame_advances=int(enabled), project_probes=2)
            samples[policy] = [dict(id="x", status="ok", batches=[batch])]
        check_joint(samples)
        samples["matched+project-carry"][0]["batches"][0]["demand_sha256"] = 2
        with self.assertRaisesRegex(ValueError, "proof changed"):
            check_joint(samples)
