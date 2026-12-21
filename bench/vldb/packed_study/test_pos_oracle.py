"""Validate the ordered frame oracle against literal exhaustive scans."""
from itertools import product
from random import Random
import unittest

from pos_oracle import Frame, certificate, charge, greedy, optimum, validate


def literal(frames, selected, ordered, weight, call, cap):
    """Spell out each prefix, including every row of key overlap."""
    stored = primary = donor = requests = reads = 0
    scans = []
    for i, f in enumerate(frames):
        size = 22 if i in selected else f.local
        stored += size
        for k in range(f.keys):
            if k or not f.continues:
                scans.append([])
            if i in selected:
                donor += f.donor
                requests += 1
            primary += size
            scans[-1].append((i if ordered else f.physical, size))
    for parts in scans:
        # Minimum adjacent read count from all legal cut positions.
        distance = [0]
        for end, (rank, size) in enumerate(parts):
            best = distance[end] + 1
            for j in reversed(range(end)):
                size += parts[j][1]
                if size > cap or parts[j][0] + end - j != rank:
                    break
                best = min(best, distance[j] + 1)
            distance.append(best)
        reads += distance[-1]
    score = 1000 * stored + weight * (primary + donor + call * (reads + requests))
    return dict(stored=stored, primary=primary, extents=reads, donor=donor,
                requests=requests, references=len(selected), score=score)


class Oracle(unittest.TestCase):
    def test_call_credit_breaks_local_optimality(self):
        frames = [Frame(1, False, 80, 27, 0), Frame(1, True, 80, 0, 1)]
        self.assertEqual(greedy(frames, 1000, 100), set())
        base = charge(frames, set(), True, 1000, 100, 120)
        exact = optimum(frames, True, 1000, 100, 120)
        self.assertEqual(exact["selected"], [0])
        self.assertEqual(base["score"] - exact["cost"]["score"], 89000)

    def test_exhaustive_reference_subsets_and_extent_partitions(self):
        random = Random(941)
        for _ in range(220):
            n = random.randrange(10)
            order = random.sample(range(n), n)
            frames = [Frame(random.randint(1, 3), bool(i and random.randrange(2)),
                            random.randint(27, 117), random.randint(27, 212), p)
                      for i, p in enumerate(order)]
            validate(frames)
            w, c = random.choice((0, 100, 2000)), random.choice((0, 16, 127))
            cap = random.randint(120, 300)
            for ordered in (False, True):
                expected = []
                for choices in product((0, 1), repeat=n):
                    picked = {i for i in range(n) if choices[i]}
                    result = literal(frames, picked, ordered, w, c, cap)
                    self.assertEqual(charge(frames, picked, ordered, w, c, cap), result)
                    expected.append((result["score"], len(picked)))
                best = optimum(frames, ordered, w, c, cap)
                self.assertEqual((best["cost"]["score"], len(best["selected"])), min(expected))
                proof = certificate(frames, ordered, w, c, cap)
                self.assertLessEqual(proof["lower"], min(expected)[0])
                self.assertLessEqual(min(expected)[0], proof["upper"])
                if ordered:
                    selected = greedy(frames, w, c)
                    a = charge(frames, selected, True, w, c, cap)
                    self.assertLessEqual(a["score"], expected[0][0])
                    self.assertEqual(a["score"] == expected[0][0], not selected)

    def test_one_cap_cut_can_realize_the_entire_certificate_gap(self):
        frames = [Frame(1, i > 0, 283, 283, i) for i in range(927)]
        proof = certificate(frames, True, 1000, 239)
        self.assertEqual(proof["overflows"], 1)
        self.assertEqual(proof["upper"] - proof["lower"], 239000)
        savings = charge(frames, {926}, True, 1000, 239)
        self.assertEqual(savings["score"], proof["lower"])
        self.assertEqual(savings["extents"], 1)
