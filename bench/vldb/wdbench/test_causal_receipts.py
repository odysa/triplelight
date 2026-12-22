"""Cross-check the archive, physical pricing failures and a bounded-copy adversarial family."""
from fractions import Fraction
from functools import lru_cache
from itertools import product
import json
import unittest

from causal import Policy
from causal_check import audit
from causal_replay import FILE, SHA256, read, replay, report
from causal_study import collect
from prepare import digest
from test_causal import example
from test_lifetime import fixture


class Receipts(unittest.TestCase):
    def test_frozen_public_transfer(self):
        self.assertEqual(digest(FILE.read_bytes()), SHA256)
        data = read(FILE)
        self.assertEqual(len(data["catalogue"]), 173)
        summary = replay(data)
        self.assertEqual((summary["corpus"]["strict"], summary["reverse"]["strict"]), (49, 59))
        self.assertEqual(sum(len(v["arms"]) for v in summary.values())*170, 65280)
        self.assertFalse(any(r["net"] > 0 and r["credit"] for v in summary.values() for r in v["arms"]))
        self.assertEqual(digest((json.dumps(summary, indent=2, sort_keys=True)+"\n").encode()),
                         "9d4341c819d90bb82ac9eaf00e1cb76f152811118f72b58e0aaf997797f63318")

    def test_corrupt_prefix_and_copied_bytes(self):
        policy = Policy(394, "whole", "last", "bank", "open")
        rows = example(policy, [0,0,1,1])
        baseline = [(1,1)]*4
        self.assertEqual(report(policy, baseline, rows)["spent"], 1)
        for i, field in [(0,"copied"), (0,"prior"), (1,"score"), (1,"saved"), (2,"bank"), (2,"fill"),
                         (3,"stock"), (3,"tested"), (3,"held")]:
            edited = rows.copy()
            edited[i] = rows[i]._replace(**{field: getattr(rows[i],field)+1})
            with self.assertRaises(ValueError, msg=field):
                report(policy, baseline, edited)
        with self.assertRaises(ValueError):
            report(policy._replace(calls="free"), baseline, rows)

    def test_geometry_and_changed_test_count(self):
        axis = [0, 17, 103, 168, 197, 231, 288, 338, 383]
        keys = [0,1,0,1,1,0]
        requests = fixture([(1+3*k,4+3*k) for k in keys], keys, 580, uncertain=True)
        data = {"catalogue": {}}
        control = collect(axis, requests, data["catalogue"])
        data["results"] = {"small": control}
        result = audit(axis, requests, data, "small")
        self.assertEqual((result["events"],result["edge_extents"]), (1152,30))
        trace = data["catalogue"][control["traces"][0]]
        trace[0] = trace[0]._replace(tested=trace[0].tested+1)
        with self.assertRaises(ValueError):
            audit(axis, requests, data, "small")


class RareRepeat(unittest.TestCase):
    def test_one_initial_copy_no_survivor_knowledge(self):
        # One frame per distinct key. In each phase the last event independently
        # repeats one of k fresh keys. With one initial copy credit, waiting is
        # allowed and a success refunds the copy. Verify the optimal recurrence
        # by enumerating all fills and stays before the unpredictable repeat.
        for k in range(2, 6):
            @lru_cache(maxsize=None)
            def best(phases, stock):
                if not phases or not stock:
                    return Fraction(0)
                outcomes = []
                for decisions in product((0,1), repeat=k):
                    if sum(decisions) > stock:
                        continue
                    resident = max((i for i,d in enumerate(decisions) if d), default=None)
                    score = 0
                    for final in range(k):
                        hit = int(final == resident)
                        score += hit + best(phases-1, stock-sum(decisions)+hit)
                    outcomes.append(Fraction(score, k))
                return max(outcomes)
            for n in (1,2,4,7):
                self.assertEqual(best(n, 1), (1-Fraction(1,k**n))/(k-1))
                self.assertLess(best(n,1), Fraction(1,k-1))
                self.assertLess(best(n,1), n)
