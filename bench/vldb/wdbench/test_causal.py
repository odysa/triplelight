"""No-lookahead examples, resource prefixes and merge order for candidate extents."""
from itertools import accumulate
from random import Random
import unittest

from causal import Controller, Demand, Policy
from causal_study import POLICIES
from source_fences import MASK_HEADER
from test_lifetime import fixture


def example(policy, keys, balance=580):
    directory = (0, 80, 160, 267, 374)
    requests = fixture([(2*k, 2*k+2) for k in keys], keys, balance)
    engine = Controller(policy)
    return [engine.step(Demand(directory, r)) for r in requests]


class Causal(unittest.TestCase):
    def test_same_prefix_disjoint_last(self):
        axis = (0, 31, 62, 93, 124)
        for policy in POLICIES:
            results = []
            for last in (0, 1):
                keys = (0, 1, last)
                requests = fixture([(2*k, 2*k+2) for k in keys], keys, 1000000)
                state = Controller(policy)
                results.append([state.step(Demand(axis, r)) for r in requests])
            self.assertEqual(results[0][:2], results[1][:2])
            # The offline slot can acquire whichever key recurs. The online
            # slot is identical at time two for both continuations.
            self.assertLessEqual(sum(r[-1].saved for r in results), 62)
            self.assertEqual(min(r[-1].saved for r in results), 0)

    def test_earned_call_funds_later_fill(self):
        policy = Policy(394, "whole", "last", "bank", "open")
        paid = example(policy, [0,0,1,1])
        self.assertEqual([r.bank for r in paid], [0, 1, 0, 1])
        self.assertEqual([r.reads for r in paid], [1, 0, 2, 0])
        self.assertEqual(sum(r.saved for r in paid), 374)
        free = example(policy._replace(calls="free"), [0,0,1,1])
        self.assertEqual(sum(r.saved for r in free), 160)
        self.assertEqual(example(policy, [1,1])[0].action, "idle")

    def test_copy_credit_can_block_a_profitable_hit(self):
        policy = Policy(394, "whole", "last", "bank", "bounded")
        restricted = example(policy, [0,1,1], 900)
        control = example(policy._replace(copies="open"), [0,1,1], 900)
        self.assertEqual([r.stock for r in restricted], [58,58,58])
        self.assertEqual((restricted[-1].saved, control[-1].saved), (0, 214))

    def test_every_legal_edge_and_each_prefix(self):
        rng = Random(197)
        for _ in range(50):
            axis = list(accumulate([0]+[rng.randrange(1,200) for _ in range(9)]))
            req = Demand(axis, fixture([(1,8)], [0], 650, uncertain=True)[0])
            for limit in (0, 31, 192, 217):
                raw = []
                for a in range(1,8):
                    for b in range(a+1,9):
                        size = axis[b]-axis[a]
                        if (a == 1 or b == 8) and size <= limit:
                            raw.append((size, (a,b)))
                self.assertEqual(list(req.spans(limit, False)), sorted(raw, key=lambda item: (-item[0],item[1])))
            with self.assertRaises(ValueError):
                req.axis[10]
        for p in POLICIES:
            settings = p._replace(ceiling=394)
            events = example(settings, [rng.randrange(2) for _ in range(20)])
            calls = copied = saved = offered = 0
            for i, event in enumerate(events, 1):
                calls += event.reads
                saved += event.saved
                copied += event.copied
                self.assertLessEqual(calls, i)
                self.assertEqual(event.bank, i-calls)
                self.assertLessEqual(event.held, settings.ceiling)
                if settings.copies == "bounded":
                    self.assertLessEqual(copied, saved+settings.ceiling-MASK_HEADER)
                if settings.replacement == "rent" and event.action == "hold":
                    offered += event.offer
                    self.assertLessEqual(offered, copied+saved)
