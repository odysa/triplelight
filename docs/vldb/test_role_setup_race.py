"""Check the switch against every prefix of small legal and seeded independent inputs."""

from collections import Counter
from itertools import combinations, permutations
from random import Random
from unittest import TestCase

from . import role_setup_checks as control
from .role_setup_race import Slices


class InsertionRace(TestCase):
    def test_slice_successors(self):
        for m in range(1, 6):
            for order in permutations(range(m)):
                ranks = Slices(order, Counter())
                for subset in range(1 << m):
                    for start in range(m):
                        active = ranks.after(subset, start)
                        expected = sorted(i for r, i in enumerate(order)
                                          if subset >> r & 1 and i >= start)
                        actual = []
                        while active:
                            rank = ranks.first(active)
                            actual.append(order[rank])
                            active ^= 1 << rank
                        self.assertEqual(actual, expected)

    def test_repeated_prefix(self):
        scan = control.repeated_prefix()
        slices = control.repeated_prefix(sliced=True)
        self.assertEqual(scan["membership"], 8000)
        self.assertEqual((slices["scan_index_reads"], slices["slice_tests"]), (125, 875))
        for key in ("charged", "finger", "linear", "issued", "discarded_probes"):
            self.assertEqual(scan[key], slices[key])

    def test_activation_counters(self):
        burst = control.burst(128)
        self.assertEqual((burst["headers"], burst["register_reads"], burst["conversion_writes"]),
                         (129, 8192, 4096))
        self.assertEqual((burst["before_membership_plain"], burst["before_extract"]), (266930, 8882))
        self.assertEqual((burst["setup"], burst["setup_writes"]), (690, 4352))
        trial = control.finish_during_miss()
        self.assertEqual((trial["switch_pending"], trial["pending_reads"]), (3, 3))
        self.assertEqual(trial["discarded_probes"], 1)

    def test_every_pair_of_short_lists(self):
        for m in range(4):
            universe = [3*i for i in range(1, m+1)]
            roster = sorted([1, *universe, 3*(m+1)])
            lists = [c for n in range(len(roster)+1) for c in combinations(roster, n)]
            for keys in permutations(universe):
                for first in lists:
                    for second in lists:
                        audit = control.Audit(keys)
                        audit.open("u")
                        for x in (*first, None, *second):
                            audit.send("u", x)

    def test_an_exact_factor_two_on_two_demanded_owners(self):
        for keys in ((2, 4), (4, 2)):
            audit = control.Audit(keys)
            audit.open(1)
            audit.send(1, 5)
            r = audit.result()
            self.assertEqual(r["charged"], 2*r["original_linear"])
            self.assertEqual(r["charged"], 4)

    def test_reordered_and_retired_streams(self):
        rng = Random(207)
        for m in (2, 3, 5, 9, 16, 17, 32, 64, 128):
            for cap, sliced in ((0, False), (1, False), (9, False), (0, True), (9, True)):
                minimum = [10*i for i in range(2, m+2)]
                rng.shuffle(minimum)
                audit = control.Audit(minimum, cap, sliced)
                heads = {}
                for i in range(40):
                    audit.open(i)
                    heads[i] = 0
                for _ in range(350):
                    i = rng.choice(list(heads))
                    step = rng.randrange(1, 5)
                    heads[i] += step
                    val = heads[i] * 10
                    audit.send(i, val)
                    if rng.getrandbits(1):
                        audit.send(i, val+3, False)
                    if heads[i] > m or not rng.randrange(5):
                        audit.send(i, None)
                        heads[i] = 0
                    if len(heads) > 2 and not rng.randrange(12):
                        audit.close(i)
                        del heads[i]

    def test_suspended_and_restarted_alias(self):
        audit = control.Audit([900, 100, 200, 400, 500, 300])
        audit.open(1)
        audit.send(1, 900)
        self.assertFalse(audit.model.visible(1, 0, 910))
        audit.send(1, 911, False)
        self.assertTrue(audit.model.visible(1, 0, 910))
        audit.open(2)
        for j in range(64):
            audit.send(2, j)
        self.assertTrue(audit.model.axis.ready)
        self.assertTrue(audit.model.visible(1, 0, 910))
        self.assertFalse(audit.model.visible(1, 0, 1000))
        audit.send(1, None)
        self.assertTrue(audit.model.visible(1, 0, 1000))
        audit.send(1, 100)
        self.assertTrue(audit.model.visible(1, 1, 100))
