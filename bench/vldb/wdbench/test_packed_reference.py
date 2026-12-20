from functools import lru_cache
from itertools import product
import random
import unittest

from packed_reference import Prefix, bound, intersection, solve


class Pages:
    def __init__(self, rows, size):
        self.frames = [rows[i:i + size] for i in range(0, len(rows), size)]
        self.blocks = len(self.frames)

    def entry(self, i):
        return self.frames[i][-1]

    def read(self, i):
        return self.frames[i]


def reader(graph, page_size):
    indexes = {"pos": Pages(sorted((p, o, s) for s, p, o in graph), page_size),
               "pso": Pages(sorted((p, s, o) for s, p, o in graph), page_size)}

    @lru_cache(maxsize=128)
    def prefix(name, *key):
        return Prefix(indexes[name], Pages.read, key)
    return prefix


class Reference(unittest.TestCase):
    def test_clipped_prefixes_repeated_words_and_upper_sentinel(self):
        max_id = (1 << 64) - 1
        graph = {(x, 1, y) for y in (1, 2, 3) for x in (1, 2, 3, max_id)} | {(max_id, 2, 2)}
        for size in range(1, 11):
            prefix = reader(graph, size)
            a, b = prefix("pos", 1, 2), prefix("pos", 2, 2)
            self.assertEqual(list(a.scan()), [(1,), (2,), (3,), (max_id,)])
            self.assertEqual(list(intersection([a, b, a])), [max_id])
            self.assertEqual(list(intersection([a, prefix("pos", 1, 4)])), [])
            self.assertEqual(list(intersection([prefix("pos", 3, 1), b])), [])

    def test_cap_and_late_empty_product(self):
        prefix = reader({(x, 9, 1) for x in range(1, 8)}, 3)
        groups = [[("x", 9, 1)], [("y", 9, 1)]]
        self.assertEqual(bound(groups, prefix, 50), (49, [{"rows": 7}, {"rows": 7}]))
        self.assertEqual(bound(groups, prefix, 10), (14, [{"rows": 7}, {"at_least": 2}]))
        groups.append([("z", 9, 2)])
        self.assertEqual(bound(groups, prefix, 2), (0, [{"at_least": 3}, {"at_least": 1}, {"rows": 0}]))

    def test_against_direct_cartesian_assignments(self):
        rng = random.Random(47)
        relations = [(s, p, o) for s, p, o in product((*"abc", 1, 2), (6, 7), (*"abc", 1, 2))]
        for _ in range(240):
            graph = {(s, p, o) for s, p, o in product(range(1, 5), (6, 7), range(1, 5))
                     if rng.randrange(4) == 0}
            prefix = reader(graph, rng.randrange(1, 5))
            atoms = rng.choices(relations, k=rng.randrange(1, 6))
            names = sorted({x for atom in atoms for x in atom if isinstance(x, str)})
            expected = []
            for values in product(range(1, 5), repeat=len(names)):
                env = dict(zip(names, values, strict=True))
                if all(tuple(env.get(x, x) for x in atom) in graph for atom in atoms):
                    expected.append(values)
            self.assertEqual(sorted(solve(atoms, names, prefix)), expected)
