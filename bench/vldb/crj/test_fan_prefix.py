"""Dense, staged and immediate enumerations on small adversarial fans."""
from itertools import product
from unittest import TestCase

from bench.vldb.crj.fan_prefix import MAX64, MAX_GROUP, WIDTH, profile, summarize


class PrefixProof(TestCase):
    def verify(self, groups, answer, normal=False):
        """Use full tuples as trie keys and independently retain both small masks."""
        def pair(x, y):
            return (x, y) if normal else (y, x)

        direct = {}
        dense = []
        for c, w in groups:
            for x, y in product(w, repeat=2):
                key = pair(x, y)
                direct[key] = answer(*key)
                if direct[key]:
                    dense.append((c, x, y))

        def emit(c, w, bits):
            return [(c, w[b//WIDTH], w[b % WIDTH]) for b in range(WIDTH**2) if bits >> b & 1]

        online = []
        masks = {(): 0}
        distinct = {}
        calls = extra = 0
        for c, w in groups:
            p = max(i for i in range(len(w)+1) if w[:i] in masks)
            bits = masks[w[:min(p, WIDTH)]]
            for i, x in enumerate(w):
                for j, y in enumerate(w):
                    key = pair(x, y)
                    within = max(i, j) < WIDTH
                    if max(i, j) >= p:
                        calls += 1
                        yes = distinct.setdefault(key, answer(*key))
                        if yes and within:
                            bits |= 1 << (WIDTH*i+j)
                    elif within:
                        yes = bits >> (WIDTH*i+j) & 1
                    elif len(w) > WIDTH:
                        extra += 1
                        yes = distinct[key]
                    if yes and len(w) > WIDTH:
                        online.append((c, x, y))
            for d in range(p+1, len(w)+1):
                masks[w[:d]] = (bits & sum(((1 << d)-1) << (i*WIDTH) for i in range(d))
                                if d <= WIDTH else 0)
            if len(w) <= WIDTH:
                online.extend(emit(c, w, bits))

        staged = []
        paint = {(): 0}
        reads = 0
        for w in masks:
            if not 0 < len(w) <= WIDTH:
                continue
            last = len(w)-1
            paint[w] = paint[w[:-1]]
            for i, j in product(range(len(w)), repeat=2):
                if max(i, j) == last:
                    paint[w] |= int(distinct[pair(w[i], w[j])]) << (WIDTH*i+j)
                    reads += 1
        for c, w in groups:
            if len(w) <= WIDTH:
                staged.extend(emit(c, w, paint[w]))
            else:
                reads += len(w)**2
                staged.extend((c, x, y) for x, y in product(w, repeat=2) if distinct[pair(x, y)])
        result = profile(groups, list(direct), direct, normal=normal)
        counts = summarize(result)
        totals = result["totals"]
        order = list(direct)
        self.assertEqual(dense, staged)
        self.assertEqual(dense, online)
        self.assertEqual(order, list(distinct))
        self.assertEqual(totals["pairs"], len(order))
        self.assertEqual(totals["accepted"], len(dense))
        self.assertEqual(totals["calls"], calls)
        self.assertEqual(counts["staged_lookups"], reads)
        self.assertEqual(counts["online_lookups"], extra)
        self.assertTrue(paint.items() <= masks.items())
        return totals, counts

    def test_exhaustive_duplicates_and_orientations(self):
        words = [w for d in range(1, 4) for w in product((1, 2), repeat=d)]
        for a, b, answer_bits, normal in product(words, words, range(16), (True, False)):
            def answer(x, y):
                return bool(answer_bits >> (2*(x-1)+y-1) & 1)
            self.verify([(71, a), (71, b)], answer, normal)

    def test_nonterminal_old_prefix(self):
        groups = [(10, (1, 2, 3)), (9, (1, 2)), (5, (1, 2, 4))]
        totals, counts = self.verify(groups, lambda x, y: x > y)
        self.assertEqual((totals["calls"], totals["skipped"], counts["terminals"]), (14, 8, 3))

    def test_wide_first_bit63_back_to_narrow(self):
        full = tuple(range(1, 11))
        groups = [(7, full), (1, full[:8]), (MAX64, full[:9]), (7, full)]
        for normal in (False, True):
            for answer in (lambda x, y: x == 8 == y, lambda x, y: x < y,
                           lambda x, y: True, lambda x, y: False):
                t, counts = self.verify(groups, answer, normal)
                self.assertEqual((t["paint"], t["wide"]), (64, 281))
                self.assertEqual(counts["online_lookups"], (81-64)+(100-64))

    def test_same_pairs_disjoint_prefixes(self):
        w = (1, 2, 3)
        t, _ = self.verify([(9, w), (8, w[::-1])], lambda x, y: True)
        self.assertEqual((t["pairs"], t["calls"], t["skipped"]), (9, 18, 0))

    def test_wrong_shell_order_and_corrupt_input(self):
        dense = list(product((1, 2, 3), repeat=2))
        by_shell = sorted(dense, key=max)
        self.assertEqual((dense[2], by_shell[2]), ((1, 3), (2, 1)))
        valid = dict.fromkeys(dense, True)
        for seq in (by_shell, dense+[dense[0]], dense[:-1]):
            with self.assertRaises(ValueError):
                profile([(1, (1, 2, 3))], seq, valid, normal=True)
        with self.assertRaises(ValueError):
            profile([(1, (1, 2))], dense, valid, normal=True)
        with self.assertRaises(ValueError):
            profile([(1, (1, 2, 3))], dense, valid, limit=2)
        for invalid in [(1, ()), (0, (1,)), (1, (0,)), (1, (MAX64+1,)), (1, (1,)*(MAX_GROUP+1))]:
            with self.assertRaises(ValueError):
                profile([invalid], [(1, 1)], {(1, 1): True})
        self.assertEqual(summarize(profile([], [], {}, limit=0))["max_width"], 0)
