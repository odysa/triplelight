import unittest

from .bound_selection import PRIMARY, CONTROLS, design, plan_check, plan_summary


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
