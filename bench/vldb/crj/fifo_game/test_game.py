"""Small constructive positives, informative failures, and tamper checks."""

from dataclasses import replace
from fractions import Fraction as Q
from unittest import TestCase

from .game import Game, four_blocks, prior, solve
from .graph import Batch, Family, Observation, metadata
from .verify import _legal, grid, posterior, verify_family, verify_value
from .witness import profile, shared_positive, tied_bill
from .terminal import bill, compile_work


class Tests(TestCase):
    def test_two_worlds_per_side(self):
        game = profile(Family((1, 2), 1, 256))
        value = solve(game)
        self.assertEqual((game.reveal, game.finish), ((2, 7), (6, 12)))
        self.assertEqual(value.deterministic, Q(19, 12))
        self.assertEqual(value.randomized, Q(193, 144))
        self.assertEqual(dict((t, w) for w, t in value.lottery), {(2,): Q(5, 12), (1, 2): Q(7, 12)})
        self.assertEqual(prior(game, value), (Q(1, 12), Q(5, 12)))

    def test_raw_schedule(self):
        # No rank shortcut while running the observed scripts. A departure is
        # detected by comparing a returned cell to the public reference word.
        family = Family((1, 2, 3, 4), 1, 256)
        base, positive = Observation(family.reference()), Observation(family.positive())
        game = profile(family)
        bound = solve(game)
        for side in (0, 1):
            for length in family.levels:
                obs = Observation(family.negative(side, length))
                total = Q(0)
                for weight, ends in bound.lottery:
                    for first in (0, 1):
                        order = ((arm, rank) for j, stop in enumerate(ends)
                                 for arm in (first, 1 - first)
                                 for rank in range(game.reveal[ends[j-1]-1] if j else 0,
                                                   game.reveal[stop-1]))
                        paid = [0, 0]
                        for arm, rank in order:
                            paid[arm] += 1
                            if obs.words[arm][rank] != base.words[arm][rank]:
                                self.assertEqual(side, arm)
                                paid[arm] = len(obs.words[arm])
                                break
                        self.assertIs(_legal(obs, *paid, True), False)
                        total += weight * sum(paid) / 2
                self.assertEqual(total / obs.optimum(True), bound.randomized)
        t = game.reveal[-1]
        for meet in (False, True):
            stop = positive.optimum(meet, t) - t
            self.assertIs(_legal(positive, stop, t, meet), True)
            self.assertIsNone(_legal(positive, stop - 1, t, meet))

    def test_repeats(self):
        small = dict(F=8, U=6, R=7, optimum=14, cost=28, ties=7, repeated_ties=1)
        self.assertEqual(tied_bill(1, 1, 2), small)
        heavy = tied_bill(1, 4, 16, 10)
        self.assertEqual((heavy["cost"], heavy["F"], heavy["U"], heavy["R"]), (2320, 832, 82, 232))

    def test_positive_sharing_changes_the_comparator(self):
        # In an enlarged model, one cached y -> g proof makes the second
        # root cost only x2 -> y. The same strict algorithm now exceeds 2.
        small = tied_bill(1, 1, 2)
        memo_price = 2 * (4 + 1)
        self.assertGreater(small["cost"], 2 * memo_price)

    def test_terminal_orientation(self):
        # Equal labelled degrees. x=3, g=6. Only one lead ends the batch.
        first = Batch(((3, 6), (3, 7), (1, 6), (4, 2)), (3,), 6)
        second = Batch(((3, 6), (3, 2), (4, 6), (1, 7)), (3,), 6)
        self.assertEqual(metadata(first.adjacency(), 0), metadata(second.adjacency(), 0))
        for meeting in (False, True):
            for world, gain in [(first, (2, 0)), (second, (0, 2))]:
                out = bill(compile_work(world, meeting), 1, 1)
                self.assertEqual((out.optimum, out.strict), (2, 4))
                self.assertEqual(out.gains("coin"), gain)

    def test_terminal_repeat(self):
        for private, gains in [(False, (2, 2)), (True, (2, 0))]:
            graph = shared_positive(1, 1, 2, private=private)
            out = bill(compile_work(graph, True), 1, 1)
            self.assertEqual(out.strict, 2 * out.optimum)
            self.assertEqual(out.gains("coin"), gains)

    def test_critical_prefix(self):
        # Final-prefix-only weighting is strictly weaker on a sparse family.
        game = profile(Family((1, 2, 3, 4, 20), 0))
        value = solve(game)
        self.assertEqual(value.transfer, (0, 1, 2, 3))
        self.assertEqual(value.randomized, Q(125, 76))
        self.assertGreater(value.randomized, Q(4157, 2636))
        with self.assertRaises(ValueError):
            four_blocks(game, 0)

    def test_inference(self):
        # Against the stronger permission, the zero-prior positive world
        # can become the binding worst case under a conventional denominator.
        family = Family((1,), 5, 256)
        _, _, ratio = posterior(family, True, infer=True)
        self.assertEqual(ratio, Q(12, 29))
        self.assertGreater(ratio, Q(9, 22))
        _, _, ratio = posterior(family, True, infer=True, own_reference=True)
        self.assertEqual(ratio, Q(3, 2))

    def test_billing_transfer(self):
        # A rank game only. Non-monotone caps need the later, tighter prior.
        game, bill = Game((1, 2), (2, 2)), (1, 2)
        value = verify_value(game, solve(game, bill), bill)
        self.assertEqual(value.transfer, (1, 1))
        self.assertEqual(value.randomized, Q(3, 2))
        self.assertEqual(grid(game, value, bill), 9)

    def test_global_headers(self):
        for size, n in ((4, 1), (256, 51)):
            family = Family((n,), 1)
            ref = metadata(family.reference().adjacency(), 1, size)
            alt = metadata(family.positive().adjacency(), 1, size)
            self.assertEqual([x[0] for x in ref], [x[0] for x in alt])
            self.assertNotEqual(ref, alt)
            verify_family(Family((n,), 1, size))

    def test_extended_peek_breaks_the_game(self):
        family = Family((1, 2), 1, 256)
        worlds = [family.positive()] + [family.negative(s, k) for k in family.levels for s in (0, 1)]
        signals = [metadata(world.adjacency(), 2, 256) for world in worlds]
        self.assertEqual(len(set(signals)), len(signals))
        # One unrestricted center in the incoming x list tells which side to
        # finish, even when only ordinary FIFO certificates are admissible.
        choice = ["positive", "F", "R", "F", "R"]
        mapping = {}
        for world, label in zip(worlds, choice):
            center = world.adjacency()[1][world.roots[0]][1]
            self.assertEqual(mapping.setdefault(center, label), label)
        # A single unrestricted membership probe suffices to infer the sign.
        self.assertEqual([(w.goal, w.roots[0]) in w.arcs for w in worlds],
                         [True, False, False, False, False])

    def test_malformed(self):
        for levels, a, block in [((), 1, 3), ((1, 1), 1, 3), ((0,), 1, 3), ((True,), 1, 3),
                                 ((1,), -1, 4), ((1,), 0, 256), ((1,), 3, 4)]:
            with self.assertRaises(ValueError):
                Family(levels, a, block)
        for d, c in [((1, 2), (3, 2)), ((True,), (2,)), ((2,), (1,)), ((2, 2), (3, 4))]:
            with self.assertRaises(ValueError):
                Game(d, c)
        with self.assertRaises(ValueError):
            tied_bill(0, 1, 2)

    def test_tamper(self):
        game = Game((2, 7), (6, 12))
        v = solve(game)
        for bad in [replace(v, lottery=((Q(1), (2,)),)), replace(v, transfer=(0, 0)),
                    replace(v, randomized=v.randomized + 1), replace(v, lottery=((Q(1), (1,)),))]:
            with self.assertRaises(ValueError):
                verify_value(game, bad, game.finish)
        for fake in [v.deterministic + 1, v.deterministic - 1]:
            with self.assertRaises(ValueError):
                grid(game, replace(v, deterministic=fake), game.finish)
