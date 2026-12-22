"""Every scenario is a translation, including those blocked by missing anchors."""

from collections import Counter
from pathlib import Path
import json
import unittest

from factor_filter_trials import PRIMARY, SPLIT
from factor_scope import digest
from factor_shift import CONSUMERS

ROOT = Path(__file__).resolve().parents[2] / "results/optional-shift"
PINS = {"local": "b67ba641a4f9f7d5d2700d314162a99f387d3f0fe57c48aac9aab53501bc6546", "split": "cb3f7b5892770903a99f6fa8e5cfa6712a7ecd489647286ba442ef6a84352180"}


class Translations(unittest.TestCase):
    def test_conditional_scope_preserves_every_assigned_cell(self):
        observed = eligible = hypothetical = assigned = 0
        for tag, modes in (("local", PRIMARY), ("split", SPLIT)):
            path = ROOT / f"conditional-{tag}.json"
            raw = path.read_bytes()
            self.assertEqual(digest(raw), PINS[tag])
            report = json.loads(raw)
            self.assertEqual(report["controls"], digest((ROOT / "commitment.json").read_bytes()))
            self.assertEqual(report["measured_anchors"], 47 * len(modes))
            self.assertEqual(report["unmeasured_scenarios"], 47 * len(modes) * len(CONSUMERS))
            self.assertEqual(set(report["all"]), set(modes))
            for mode, overall in report["all"].items():
                self.assertEqual(overall["assignments"], 47)
                self.assertEqual(sum(overall["scenarios"].values()), 47 * len(CONSUMERS))
                for category in ("observed_ordered", "scenarios", "conditional_probes"):
                    by_tier = Counter()
                    for group in report["tiers"].values():
                        by_tier.update(group[mode][category])
                    self.assertEqual(dict(by_tier), overall[category])
                common = overall["conditional_probes"].get("eligible_anchors", 0)
                self.assertLessEqual(common, overall["observed_ordered"]["complete"])
                self.assertLessEqual(common * len(CONSUMERS), overall["scenarios"].get("predicted", 0))
                observed += overall["observed_ordered"]["complete"]
                eligible += common
                hypothetical += overall["scenarios"].get("predicted", 0)
                assigned += overall["assignments"]
        self.assertEqual(assigned, 376)
        self.assertEqual((observed, eligible, hypothetical), (369, 352, 1056))

    def test_projection_omits_expensive_completed_anchors(self):
        sources = {"local": "83783789285e321c54485cce21cd8cd112aa1cce4004b171fe2199c8bdf1550d",
                   "split": "595de0a39a91ccca3f541bf6226e38cdf2de9888f41fb9994c10f5228434a816"}
        anchors, eligible, blocked = Counter(), Counter(), Counter()
        for tag, pin in sources.items():
            report = json.loads((ROOT / f"conditional-{tag}.json").read_bytes())
            self.assertEqual(report["comparison"], pin)
            for name, row in report["all"].items():
                anchors.update(row["observed_ordered"])
                eligible.update(row["conditional_probes"])
                blocked.update(row["scenarios"])
                self.assertEqual(report["tiers"]["native"][name]["scenarios"]["basis_incomplete"], 9)
                self.assertEqual(row["scenarios"], dict(predicted=132, basis_incomplete=9))
                active = row["conditional_probes"]
                self.assertEqual(active["eligible_anchors"], 44)
                self.assertEqual([active["ordered_anchor"] - active[k] for k in CONSUMERS],
                                 [635330, 879864, 977094])
        self.assertEqual(anchors, dict(complete=369, seeks=142879357, counts=143585588))
        self.assertEqual(eligible, dict(eligible_anchors=352, ordered_anchor=103408616,
                                        direct=98325976, follow=96369704, defer=95591864))
        self.assertEqual(blocked, dict(predicted=1056, basis_incomplete=72))
        omitted = anchors["seeks"] + anchors["counts"] - eligible["ordered_anchor"]
        self.assertEqual(omitted, 183056329)
        self.assertGreater(omitted, eligible["ordered_anchor"])
