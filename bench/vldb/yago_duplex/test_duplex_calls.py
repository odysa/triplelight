"""Independent checks of fragment, fractional and workspace-adjusted read bounds."""

from fractions import Fraction
from itertools import accumulate
from random import Random
import unittest

from duplex_calls import certificate, minimum, sequence
from demand_exhaust import subsets
from demand_inputs import Scene
from demand_primary import split


def solutions(scene):
    for selected in subsets(scene.offers):
        if not selected:
            continue
        union = {d for i in selected for d in scene.offers[i]}
        displaced = sum(scene.primary[i] - 22 for i in selected)
        excess = sum(scene.donors[d] for d in union) - displaced
        fragments = sum(i - 1 not in selected or scene.offers[i - 1][-1] != scene.offers[i][0]
                        for i in selected)
        yield excess, fragments, displaced


class ColdCertificates(unittest.TestCase):
    def test_all_active_subsets_and_ratio(self):
        rng = Random(78219)
        for _ in range(120):
            n = rng.randrange(1, 9)
            native = tuple(rng.randint(27, 210) for _ in range(n))
            widths = tuple(rng.randint(27, 210) for _ in range(n + 1))
            ranks = list(range(n))
            rng.shuffle(ranks)
            scene = Scene(native, widths, {k: (i, i + 1) for i, k in enumerate(ranks)}, frozenset())
            options = list(solutions(scene))
            sequence_items = list(sequence(scene))
            for c in (Fraction(0), Fraction(117, 2), Fraction(256)):
                for reserve in (False, True):
                    witness = minimum(scene, sequence_items, c, reserve=reserve)
                    expect = min(f + c * (1 - (Fraction(s, 12343) if reserve else count))
                                 for f, count, s in options)
                    self.assertEqual(Fraction(witness["scaled"], witness["scale"]), expect)
            receipt = certificate(scene)
            ratios = [Fraction(f, count - 1) for f, count, _ in options if count > 1]
            if min(f for f, _, _ in options) <= 0:
                self.assertEqual(receipt["outcome"], "payload_bound_fails")
            elif ratios:
                self.assertEqual(Fraction(*receipt["threshold"]), min(ratios))
            else:
                self.assertEqual(receipt["outcome"], "positive_all_prices")

    def test_restoring_a_primary_group(self):
        # Exercise actual ceiling transitions and skips independently of the linear objective.
        rng = Random(9335)
        for _ in range(100):
            native = [rng.randint(27, 6171) for i in range(rng.randint(100, 800))]
            inline = list(accumulate(native, initial=0))
            chosen = list(accumulate((22 if rng.randrange(4) else frame for frame in native), initial=0))
            prior = 0
            for cut in [*split(chosen, 0, len(native), 249802), len(native)]:
                saved = (inline[cut] - inline[prior]) - (chosen[cut] - chosen[prior])
                calls = len(list(split(inline, prior, cut, 262144)))
                self.assertGreaterEqual(saved, calls * 12343)
                prior = cut
