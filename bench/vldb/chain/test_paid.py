"""Focused traps for prefix observations, decision pricing and off-center evidence."""

import gzip
import unittest
from dataclasses import replace

from .model import evaluate
from .native import check, counters
from .paid import guarded, locality, pilot
from .paid_native import predict
from .paid_plan import PUBLIC, delay, roster
from .shadow import build


class Paid(unittest.TestCase):
    def test_equality_and_one_more_returned_bit(self):
        for h in (2, 3):
            graph, seeds, v = delay(6, h)
            state, rows = guarded(graph, seeds)
            self.assertEqual(state.close, h == 3)
            self.assertEqual(rows[0].passes[v], h + 1)
            self.assertEqual(rows[2].passes[v], 1)

    def test_returned_is_a_union(self):
        # Three bits share one reactivation at vertex zero.
        state = pilot(((1,), (2,), (3,), (0,)), range(4))
        self.assertEqual(state.returned, 0b1110)
        self.assertEqual(state.reactivated, 1)
        self.assertTrue(state.close)
        # Three reactivated seeds share a single bit.
        state = pilot(((), (), (), (0, 1, 2)), range(4))
        self.assertEqual(state.returned, 0b1000)
        self.assertEqual(state.reactivated, 0b111)
        self.assertFalse(state.close)

    def test_unrelated_clone_is_hidden(self):
        baseline = build(5, 3, 2, 2)
        other = build(5, 3, 2, 2, 2, "split")
        self.assertGreater(locality(baseline, other, 2, 2), 0)
        with self.assertRaises(ValueError):
            locality(baseline, other, 0, 2)
        rows = list(other.rows)
        rows[other.seeds[0]] = ()
        with self.assertRaises(ValueError):
            locality(baseline, replace(other, rows=tuple(rows)), 2, 2)

    def test_native_choice_is_paid_in_full(self):
        _, world = next(roster())
        graph, seeds, _ = world
        traces = evaluate(graph, seeds)
        rows = [counters(world, i, r) for i, r in enumerate(traces)]
        state = pilot(graph, seeds)
        paid = predict(graph, seeds, state, rows)
        self.assertEqual(paid["work"], sum(list(paid.values())[1:10]) + 1)
        trace = traces[2 if state.close else 0]
        first = gzip.decompress((PUBLIC / "native.tsv.gz").read_bytes()).decode("ascii").splitlines()[4]
        check(iter([first]), 0, "PaidFifo", paid, trace)
        for key in ("raw_choices", "closed_choices", "returned", "alias_work", "work", "peak"):
            wrong = {**paid, key: paid[key] + 1}
            with self.subTest(metric=key), self.assertRaises(ValueError):
                check(iter([first]), 0, "PaidFifo", wrong, trace)


if __name__ == "__main__":
    unittest.main()
