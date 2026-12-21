"""Check arithmetic answers independently on graph and prefix boundaries."""
import unittest

from catalog import catalog


class Arithmetic(unittest.TestCase):
    def test_small_graph(self):
        for n, needles in ((37, False), (1021, True), (2043, True), (6543, True)):
            with self.subTest(n=n):
                _, triples, suite, answers = catalog(n, needles)
                self.assertGreater(triples, n)
                self.assertEqual(len(suite), 45 if needles else 29)
                self.assertEqual(suite.keys(), answers.keys())
