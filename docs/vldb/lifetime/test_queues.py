"""Cost-lattice and executable witness checks, including simultaneous opening and refund."""

from itertools import combinations_with_replacement, product
from random import Random
from unittest import TestCase

from . import lattice, reference
from .ports import Minimum
from .queues import Queues, Use


def check(queues, costs, hold):
    value = reference.full(queues, costs, hold)
    if hold and all(not (step.private or step.scratch) for row in queues for step in row):
        if lattice.peak(queues, costs) != value:
            raise AssertionError("independent lattice disagreement")
    model = Queues(queues, costs, hold=hold)
    if model.decide(value-1) is not None:
        raise AssertionError("admitted below optimum")
    for cap in (value, value+2):
        word = model.decide(cap, trace=True)
        if word is None or not value <= reference.execute(queues, costs, word, hold) <= cap:
            raise AssertionError("invalid clipped schedule")


def enumerate_fixtures(width):
    """Four queues, both individual labels together or separately, or no labels."""
    step = tuple(Use(labels) for labels in ((), ("a",), ("b",), ("a", "b")))
    for jobs in product(step, repeat=width):
        for stages in combinations_with_replacement(range(width+1), 3):
            yield [jobs[left:right] for left, right in zip((0, *stages), (*stages, width), strict=True)]


def randomized(count):
    rng = Random(32)
    for i in range(count):
        n = rng.randrange(1, 6)
        costs = {i: (w, rng.randrange(w+1)) for i, w in enumerate(rng.choices(range(12), k=n))}
        queues = []
        for _ in range(1+rng.randrange(5)):
            row = []
            for _ in range(rng.randrange(4)):
                labels = tuple(rng.choices(range(n), k=rng.randrange(4)))
                row.append(Use(labels, rng.randrange(5), rng.randrange(4) if i % 3 else 0))
            queues.append(row)
        yield queues, costs


class Edges(TestCase):
    def test_labels_and_ties(self):
        visits = 0
        for queues in enumerate_fixtures(3):
            costs = {"a": (2, 1), "b": (3, 3)}
            for hold in (False, True):
                check(queues, costs, hold)
                visits += 1
        self.assertEqual(visits, 2560)

    def test_random_batches_with_duplicates(self):
        for queues, costs in randomized(250):
            for hold in (False, True):
                check(queues, costs, hold)

    def test_empty_and_singleton(self):
        for empty in ([], [[]], [[], [], []]):
            self.assertEqual(Queues(empty, {}).optimum(), (0, ()))
        queues = [[Use(("a", "a"))]]
        costs = {"a": (12, 11)}
        self.assertEqual(Queues(queues, costs).optimum(), (12, (0,)))
        self.assertEqual(Queues(queues, costs, hold=False).optimum(), (1, (0,)))

    def test_refund_changes_the_correct_ingress(self):
        # The longest predecessor dies at this cut. Forcing the common rule would charge six.
        queues = [[Use((c,)) for c in row] for row in ("ac", "a", "b")]
        costs = {"a": (3, 2), "b": (5, 4), "c": (2, 2)}
        model = Queues(queues, costs)
        self.assertEqual(model.states, 4)
        self.assertEqual(model.optimum()[0], 5)
        self.assertEqual(reference.full(queues, costs), 5)
        model.common = True
        self.assertEqual(model.optimum()[0], 6)

    def test_inexact_or_negative_prices(self):
        for amount in ((3, 4), (3, -1), (-1, 0), (5, 1.0), (True, False)):
            with self.assertRaises(ValueError):
                Queues([[]], {42: amount})
        with self.assertRaises(ValueError):
            Queues([[Use((), -1)]], {})
        with self.assertRaises(ValueError):
            Queues([[]], {}).decide(2.5)

    def test_directional_minimum(self):
        entries = [3, -1, 2, 4, 2]
        data = Minimum(entries)
        for left, right, delta in ((0, 5, 3), (0, 1, -7), (2, 5, -1), (1, 3, 9)):
            data.add(left, right, delta)
            for k in range(left, right):
                entries[k] += delta
            for a, b in combinations_with_replacement(range(6), 2):
                for cap in range(-2, 9):
                    works = [k for k in range(a, b) if entries[k] <= cap]
                    self.assertEqual(data.find(a, b, cap, True), max(works, default=-1))
                    self.assertEqual(data.find(a, b, cap, False), min(works, default=-1))
