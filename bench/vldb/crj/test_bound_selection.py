import json
from pathlib import Path
import unittest

from .bound_selection import (
    CONTROLS, PRIMARY, compare, design, logical_tests, pair_comparison, plan_check, plan_summary,
)


class BoundSelection(unittest.TestCase):
    def test_complete_mirrored_design(self):
        runs = list(design())
        self.assertEqual(len(runs), 114)
        for cap, scheduler in {(r["budget_mib"], r["scheduler"]) for r in runs}:
            panel = [(r["case"], r["arm"]) for r in runs
                     if r["budget_mib"] == cap and r["scheduler"] == scheduler]
            forward = panel[:len(panel)//2]
            self.assertEqual(forward, panel[::-1][:len(forward)])
            keys = PRIMARY + CONTROLS if (cap, scheduler) == (1024, "default") else PRIMARY
            self.assertEqual(forward, [(k, a) for k in keys for a in ("baseline", "unset", "bound")])

    def test_conditional_memory_ladder(self):
        runs = list(design(True))
        self.assertEqual(len(runs), 168)
        self.assertTrue(all(r["scheduler"] == "default" for r in runs))
        for cap in (64, 32, 16, 8, 4, 2, 1):
            panel = [(r["case"], r["arm"]) for r in runs if r["budget_mib"] == cap]
            forward = [(k, arm) for k in PRIMARY for arm in ("baseline", "unset", "bound")]
            self.assertEqual(panel, forward + list(reversed(forward)))

    def test_public_plan_excludes_text_and_elapsed_time(self):
        line = ("plan_trace strategy=greedy patterns=2 in=1 out=4 us=353 path_selection=bound "
                "selection_in=12 selection_kept=2 selection_bytes=384 order=1,0 "
                "| #1[?s private ?x] access=probe in=1 out=12 us=7 "
                "| #0[?s private ?y] access=merge in=2 out=4 us=19")
        plan, = plan_summary(["not a trace", line])
        self.assertEqual(plan, dict(position="bound", out=4, order=[1, 0],
                                    selection_in=12, selection_kept=2, selection_bytes=384,
                                    steps=[[1, 12], [2, 4]]))
        plan_check(plan, True)
        with self.assertRaises(ValueError):
            plan_check(plan, False)
        for bad in (dict(selection_kept=3), dict(selection_bytes=95), dict(order=[1, 1]),
                    dict(out=3), dict(steps=[[1, 13], [2, 4]]), dict(us=123)):
            with self.assertRaises(ValueError):
                plan_check(plan | bad, True)

    def test_unchanged_and_empty_selection(self):
        prefix = "plan_trace strategy=greedy patterns=1 in=1 out=0 us=7 "
        step = " order=0 | #0[?s private ?x] access=probe in=1 out=6 us=2"
        for fields in ("path_selection=late",
                       "path_selection=bound selection_in=6 selection_kept=0 selection_bytes=48"):
            plan, = plan_summary([prefix + fields + step])
            plan_check(plan, True)
        stream, = plan_summary([prefix + step.replace("probe", "path-membership").replace("out=6", "out=0")])
        self.assertEqual(stream["position"], "stream")
        plan_check(stream, False)

    def test_witness_probes_are_bounded_and_explicit(self):
        line = ("plan_trace strategy=greedy patterns=3 in=1 out=4 us=353 path_selection=lookahead "
                "selection_probes=4 selection_choices=1 order=2,0,1 "
                "| #2[?s private ?x] access=path-membership in=1 out=2 us=7 "
                "| #0[?s private ?y] access=merge in=2 out=4 us=19 "
                "| #1[?s private ?z] access=hash in=4 out=4 us=20")
        plan, = plan_summary([line])
        plan_check(plan, True)
        with self.assertRaises(ValueError):
            plan_check(plan, False)
        for change in (dict(selection_probes=257), dict(selection_choices=0), dict(selection_choices=5)):
            with self.assertRaises(ValueError):
                plan_check(plan | change, True)

    def test_inference_uses_unfiltered_producer_and_checks_every_prior_step(self):
        order = [2, 3, 0, 1]
        stock = dict(position="late", order=order, steps=[[1, 3], [3, 56], [56, 20], [20, 8]])
        candidate = dict(position="lookahead", order=order, steps=[[1, 3], [3, 5], [5, 3], [3, 2]],
                         selection_choices=1)
        self.assertEqual(logical_tests(stock, stock), 8)
        self.assertEqual(logical_tests(stock, candidate), 56)
        for wrong in (dict(selection_choices=3), dict(order=order[::-1]),
                      dict(steps=[[1, 5], [5, 5], [5, 3], [3, 2]]),
                      dict(steps=[[1, 3], [3, 57], [57, 3], [3, 2]])):
            with self.assertRaises(ValueError):
                logical_tests(stock, candidate | wrong)

    def test_published_panels_keep_orders_answers_and_controls(self):
        folder = Path(__file__).resolve().parents[2] / "results" / "vldb-bound-selection"
        compaction, preview, ladder = [folder / (name + ".jsonl")
                                       for name in ("compaction", "preview", "ladder")]
        effects, complete = compare(compaction, preview, ladder)
        for key in CONTROLS:
            self.assertEqual(effects[key, "control", "default"][0], "stream")
        for key in PRIMARY:
            for arm, route in (("control", "late"), ("compaction", "bound"),
                               ("preview", "lookahead")):
                work = effects[key, arm, "default"]
                self.assertEqual(work[0], route)
                self.assertEqual(work, effects[key, arm, "meeting"])
            self.assertEqual(complete[key, 96, "bound"], 2)
        with self.assertRaises(ValueError):
            compare(compaction, compaction, ladder)
        with self.assertRaises(ValueError):
            compare(compaction, ladder, preview)

    def test_replay_two_step_panel(self):
        panels = list(design(pair=True))
        self.assertEqual(len(panels), 120)
        for cap in (1024, 96, 256, 8, 2, 1):
            keys = [r["case"] for r in panels if r["budget_mib"] == cap and r["mirror"] == 0]
            cases = PRIMARY + CONTROLS if cap == 1024 else PRIMARY if cap == 96 else ("paths/213",)
            self.assertEqual(keys, [k for k in cases for _ in range(4)])
            grouped = [(r["case"], r["arm"]) for r in panels if r["budget_mib"] == cap]
            self.assertEqual(grouped, grouped[::-1])
        with self.assertRaises(ValueError):
            list(design(ladder=True, pair=True))

    def test_fusion_is_one_step_with_two_pattern_indices(self):
        line = ("plan_trace strategy=greedy patterns=2 in=1 out=7 us=100 "
                "path_selection=pair selection_prefixes=10 selection_tests=60 "
                "selection_template_bytes=24 selection_batch_bytes=384 order=1,0 "
                "| [private] access=path-pair in=1 out=7 us=92")
        plan, = plan_summary([line])
        plan_check(plan, True)
        self.assertEqual(plan["steps"], [[1, 7]])
        self.assertEqual(plan["order"], [1, 0])
        plan_check(plan | dict(selection_resumed=4), True)
        plan_check(plan | dict(selection_resumed=10, selection_batch_bytes=0), True)
        with self.assertRaises(ValueError):
            plan_check(plan, False)
        for change in (dict(selection_prefixes=0), dict(selection_tests=2), dict(selection_template_bytes=16),
                       dict(selection_resumed=11), dict(selection_resumed=10), dict(selection_resumed=-1),
                       dict(selection_batch_bytes=10), dict(steps=[[1, 10], [10, 7]]), dict(order=[1])):
            with self.assertRaises(ValueError):
                plan_check(plan | change, True)

    def test_published_two_step_panel_keeps_the_preview_controls(self):
        folder = Path(__file__).resolve().parents[2] / "results" / "vldb-bound-selection"
        counts = pair_comparison(folder / "preview.jsonl", folder / "pair.jsonl")
        self.assertEqual(sum(counts.values()), 40)
        self.assertEqual(sum(n for (_, arm, status, _), n in counts.items()
                             if arm == "bound" and status == "ok"), 8)
        self.assertEqual(sum(n for (_, _, status, _), n in counts.items()
                             if status == "memory_limit"), 26)

    def test_guarded_replay_reproduces_the_measured_two_step_panel(self):
        folder = Path(__file__).resolve().parents[2] / "results" / "vldb-bound-selection"
        old = folder / "pair.jsonl"
        new = folder / "guarded.jsonl"
        reference = folder / "preview.jsonl"
        self.assertEqual(pair_comparison(reference, old), pair_comparison(reference, new))
        first, *a = map(json.loads, old.read_bytes().splitlines())
        second, *b = map(json.loads, new.read_bytes().splitlines())
        for field in ("candidate_worker", "revision"):
            self.assertNotEqual(first.pop(field), second.pop(field))
        self.assertEqual(first, second)
        streams = 0
        for left, right in zip(a, b, strict=True):
            for plan in right["plans"]:
                if plan["position"] == "pair":
                    self.assertEqual(plan.pop("selection_resumed"), 0)
                    streams += 1
            self.assertEqual(left, right)
        self.assertEqual(streams, 8)
