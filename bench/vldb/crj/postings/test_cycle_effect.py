"""A collective exclusion can change later prices with no final component saving."""
import json
import unittest

from .cycle_effect_dispatch import check, report, small
from .report import RESULTS


class ExclusionEffect(unittest.TestCase):
    def test_seven_vertices(self):
        effects = small()
        delta = check(effects, None)
        self.assertEqual(delta["unit"]["events"], 6)
        self.assertEqual(delta["unit"]["repeat"], 0)
        self.assertEqual(delta["priced"]["cells"], 1)
        self.assertEqual(effects["unit"]["with_transfer"]["bypassed_events"], 6)
        self.assertEqual(effects["priced"]["totals"]["both"]["paid"], 59)

    def test_both_counterfactuals_and_matched_arms(self):
        r = json.loads((RESULTS / "signs" / "effect.json").read_bytes())
        net = report(r)
        self.assertEqual(net["unit"], dict(events=24, ends=4, fresh=21, repeat=-1, cells=4))
        self.assertEqual(net["priced"], dict(events=53, ends=27, fresh=29, repeat=-3, cells=9))
        r["effects"]["priced"]["with_transfer"]["delta"]["added"]["r"]["fresh"] += 1
        with self.assertRaises(ValueError):
            report(r)
