from collections import Counter
from copy import deepcopy
import unittest

from . import role_lookup as audit


def ledger(family, label):
    def lines(source):
        return audit.guard.read(source.PACKET)[family][label]

    leaders = audit.prior.leaders
    vectors = leaders.variants(lines(leaders), lines(leaders.mask), lines(leaders.fold))
    return dict(axes=audit.lineup.decode(lines(audit.lineup)),
                versions={k: (price, plain, short) for k, price, plain, short in vectors},
                traffic=audit.threshold.decode(lines(audit.threshold)))


class OrderedProbes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        groups = audit.guard.read(audit.lineup.PACKET)
        cls.items = {k: {name: ledger(k, name) for name in groups[k]}
                     for k in ("panels", "extras")}

    def test_registered_comparison_counts(self):
        for family, expected in (
                ("panels", (1248, 0, 2_732_456_578, 732_348_112, 97_584, 677_630)),
                ("extras", (960, 16, 9_839_088, 6_281_652, 54_264, 176))):
            n = wide = dynamic = finger = writes = repeats = 0
            for item in self.items[family].values():
                for key in item["traffic"]:
                    d, rejected, base = audit.prediction(item, key, "dynamic")
                    f, other, original = audit.prediction(item, key, "finger")
                    self.assertEqual((rejected, base), (other, original))
                    self.assertEqual(d["setup_moves"], f["setup_moves"])
                    self.assertEqual(d["issued"], f["issued"])
                    self.assertLessEqual(f["interior"], d["interior"])
                    n += 1
                    wide += int(not d["slot_bytes"])
                    dynamic += audit.cost(d)
                    finger += audit.cost(f)
                    writes += d["setup_moves"]
                    repeats += rejected-base
            self.assertEqual((n, wide, dynamic, finger, writes, repeats), expected)

    def test_no_field_exchange(self):
        item = self.items["panels"]["role-compact"]
        for arm in audit.ARMS:
            prediction = audit.prediction(item, ("Raw", "Forward", 0), arm)
            work, rejected, original = prediction
            row = dict(guard=arm, lookup=work.copy(), fold=dict(rejected=rejected))
            self.assertEqual(audit.normalize(row, prediction),
                             dict(guard="leaders", fold=dict(rejected=original)))
            for key in work:
                changed = deepcopy(row)
                changed["lookup"][key] += 1
                with self.subTest(arm=arm, key=key), self.assertRaises(ValueError):
                    audit.normalize(changed, prediction)
            row["fold"]["rejected"] += 1
            with self.assertRaises(ValueError):
                audit.normalize(row, prediction)

    def test_distinct_rejection_semantics(self):
        item = self.items["panels"]["role-citations"]
        for key in item["traffic"]:
            prediction = audit.prediction(item, key, "dynamic")
            work, new, old = prediction
            if new != old:
                row = dict(guard="dynamic", lookup=work, fold=dict(rejected=old))
                with self.assertRaises(ValueError):
                    audit.normalize(row, prediction)
                return
        self.fail("case must include a repeated registered minimum")

    def test_wide_cases_do_not_enter_tie_count(self):
        self.assertEqual(audit.compare_prices(Counter(wide=1), Counter(wide=1)), dict(wide=1))
        with self.assertRaises(ValueError):
            audit.compare_prices(Counter(wide=1), Counter())

    def test_distinguish_probes_from_clock_work(self):
        for policy in ("Meeting", "Forward"):
            before = dict(policy=policy, tables=dict(meeting_probes=1), ns=5, search=dict(events=[2, 2]))
            after = dict(before, tables=dict(meeting_probes=3), ns=56)
            if policy == "Meeting":
                self.assertEqual(audit.compare(before, after)["probe_changes"], 1)
            else:
                with self.assertRaises(ValueError):
                    audit.compare(before, after)
            with self.assertRaises(ValueError):
                audit.compare(before, dict(after, search=dict(events=[3, 1])))

    def test_omit_just_the_two_skew_panels(self):
        stats = {}
        for name in self.items["panels"]:
            for row in audit.breakdown(stats, "plus/" + name, "panels", "Paired"):
                row[name] = True
        self.assertEqual(set(stats["panels"]) - set(stats["without_skew"]),
                         {"role-skew", "joint-skew"})
        self.assertEqual(stats["without_skew"], stats["without_skew/Paired"])
