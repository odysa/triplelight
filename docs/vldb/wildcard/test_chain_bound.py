"""Mutate observed transcripts and check the bounded-buffer lower certificate."""

import json
from pathlib import Path
import unittest

from .chain_bound import Family, TAIL, certificate, inspect


class Adversary(unittest.TestCase):
    def test_every_cut_and_buffer(self):
        path = Path(__file__).resolve().parents[3] / "bench/results/wd-chain/bound.json"
        results = certificate()
        self.assertEqual(json.loads(path.read_bytes()), json.loads(json.dumps(results)))
        self.assertEqual(results["cuts"], dict(coalesce=1200, truncate=9650))

    def test_completions_do_not_change_a_visible_probe(self):
        family = Family(2, 4)
        reference = inspect(family.graph())
        for r in range(family.a):
            alternative = inspect(family.graph(observed=r))
            self.assertEqual(reference.reverse[:r], alternative.reverse[:r])
            self.assertEqual(alternative.r - r, (3, 2, 4)[r % 3])
            self.assertEqual(reference.forward, alternative.forward)
            self.assertEqual(reference.metadata, alternative.metadata)
        wrong = inspect(family.graph(observed=1))
        self.assertNotEqual(reference.reverse[:2], wrong.reverse[:2])
        short = inspect(family.graph(truncate=True))
        self.assertEqual(reference.forward[:2], short.forward[:2])
        self.assertNotEqual(reference.forward[:3], short.forward[:3])
        self.assertNotEqual(reference.answer, short.answer)
        self.assertEqual(reference.metadata, short.metadata)

    def test_invalid_graph_or_buffer(self):
        family = Family(2, 4)
        graph = list(family.graph())
        graph.append(graph[-1])
        with self.assertRaises(ValueError):
            inspect(graph)
        damaged = [t for t in family.graph() if t[1] == TAIL]
        with self.assertRaises(ValueError):
            inspect(damaged)
        for b in (-1, True, 2):
            with self.assertRaises(ValueError):
                family.lower(b)
        with self.assertRaises(ValueError):
            inspect(family.graph(observed=family.a))

    def test_shared_setup_and_buffer_vanish_at_scale(self):
        previous = 1
        for j in (4, 40, 400, 4000):
            value = Family(j, j).lower(3)
            self.assertLess(previous, value)
            self.assertLess(value, 2)
            previous = value
        self.assertGreater(previous, 1.998)
