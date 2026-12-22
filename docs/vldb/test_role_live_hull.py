"""Reference-preserving projections on simultaneous list cuts."""

from functools import lru_cache
from random import Random
from unittest import TestCase

from . import role_live_hull as hull, role_probe_book as books


def best(mask, prices):
    """Minimize total comparisons over all BSTs dominated by the supplied deadlines."""
    @lru_cache(maxsize=None)
    def solve(i, j, depth):
        if not mask & ((1 << j)-(1 << i)):
            return 0
        if min(prices[2*i:2*j+1]) <= depth:
            return float("inf")
        return 2*(j-i)+1+min(solve(i, p, depth+1)+solve(p+1, j, depth+1) for p in range(i, j))

    return solve(0, len(prices)//2, 0)


def surviving(mask, cut):
    return mask >> cut << cut


class Hull(TestCase):
    @classmethod
    def setUpClass(cls):
        payload = books.generate("dense")
        cls.control = books.Book("dense", payload)
        cls.model = hull.Hull(payload)

    def test_altered_equality(self):
        mask = 1 | 2 | 4 | 256
        trial = self.model.query(11, 9, 9, mask)
        self.assertEqual(self.control.lookup(11, 9, 9).pivots, (6, 0, 3, 5, 4))
        self.assertEqual((trial.hit, trial.path, trial.cut, trial.equal), (None, (6, 0, 2), 6, False))
        self.assertEqual(surviving(mask, 5), surviving(mask, 6))
        retained = self.model.query(11, 9, 13, mask)
        self.assertEqual((retained.hit, retained.equal, retained.cut), (None, True, 7))

    def test_forced_pivot(self):
        trial = self.model.query(11, 10, 2, 1 | 2 | 4 | 512)
        self.assertEqual((trial.nodes, trial.clamped, trial.skipped, trial.legacy), (5, 1, 1, 0))
        self.assertEqual((trial.path, trial.cut), ((7, 0, 2, 1), 1))

    def test_nested_masks(self):
        for n in range(3, 12):
            for m in range(3, n+1):
                for middle in range(1, 1 << (m-2)):
                    live = 1 | 2*middle | (1 << (m-1))
                    for y in range(2*m+1):
                        r = hull.validate(self.model, n, m, y, live)
                        whole = self.model.query(n, m, y, (1 << m)-1)
                        self.assertEqual(whole.path, self.control.lookup(n, m, y).pivots)
                        for k in range(1, m-1):
                            if live >> k & 1:
                                continue
                            t = self.model.query(n, m, y, live | 1 << k)
                            self.assertLessEqual(len(r.path), len(t.path))
                            self.assertLessEqual(r.nodes, t.nodes)
                            self.assertLessEqual(r.equal, t.equal)

    def test_pareto(self):
        for n, m in ((6, 6), (8, 7), (11, 9), (11, 10), (14, 10)):
            for middle in range(1, 1 << (m-2)):
                live = 1 | 2*middle | (1 << (m-1))
                prices = [len(self.model.query(n, m, y, live).path) for y in range(2*m+1)]
                self.assertEqual(best(live, prices), sum(prices))

    def test_changing_targets(self):
        rnd = Random(10537)
        altered = 0
        for _ in range(1000):
            width = rnd.randint(3, 128)
            # Historical hits are shared, but at each new list reset both cuts.
            unseen = rnd.getrandbits(width)
            for _ in range(3):
                old = new = 0
                for x in sorted(rnd.sample(range(2*width+1), min(2*width+1, 18))):
                    live = surviving(unseen, old)
                    self.assertEqual(live, surviving(unseen, new))
                    if live.bit_count() < 3:
                        break
                    first = (unseen & -unseen).bit_length()-1
                    lo = (live & -live).bit_length()-1
                    high = live.bit_length()
                    n, m = high-first, high-lo
                    y = min(2*m, max(0, x-2*lo))
                    result = hull.validate(self.model, n, m, y, live >> lo)
                    nxt = width if y >= 2*m-1 else lo+result.cut
                    self.assertGreaterEqual(nxt, new)
                    new = nxt
                    old = width if y >= 2*m-1 else lo+(y+1)//2
                    if result.hit is not None:
                        self.assertEqual(result.hit+lo, x//2)
                        unseen &= ~(1 << (x//2))
                    self.assertEqual(surviving(unseen, old), surviving(unseen, new))
                    altered += int(old != new)
        self.assertGreater(altered, 100)


    def test_both_reference_trees(self):
        rnd = Random(419)
        for payload in (b"", self.control.payload):
            model = hull.Hull(payload)
            arm = "dense" if payload else "clipped"
            book = books.Book(arm, payload)
            for _ in range(10000):
                n = rnd.randint(3, 128)
                m = rnd.randint(3, n)
                y = rnd.randint(0, 2*m)
                mask = 1 | 1 << (m-1) | 1 << rnd.randint(1, m-2)
                small = hull.validate(model, n, m, y, mask)
                fuller = hull.validate(model, n, m, y, mask | rnd.getrandbits(m))
                before = book.lookup(n, m, y)
                self.assertLessEqual(len(small.path), len(fuller.path))
                self.assertLessEqual(len(fuller.path), len(before.pivots))
                self.assertLessEqual(small.nodes, fuller.nodes)
                self.assertLessEqual(small.equal, fuller.equal)
                self.assertEqual(small.roots, before.scheduled)

    def test_real_lookups(self):
        from .role_hull_examples import verify

        observed = verify()
        self.assertEqual(observed["endpoint"]["previous"], (24, 11))
        self.assertEqual(observed["endpoint"]["price"]["path"], (24, 0))
        for name, saving in (("dense-max", 7), ("clipped-max", 6)):
            case = observed[name]
            self.assertEqual(len(case["previous"])-len(case["price"]["path"]), saving)

    def test_registered_forecasts(self):
        from . import role_hull_profile as profile
        from . import role_mask_calls as pulses
        import json

        data = pulses.payload()
        for payload, name in ((self.control.payload, "hull-forecast"), (b"", "hull-clipped")):
            path = profile.PACKET.with_name(name+".json")
            self.assertEqual(profile.report(data, payload), json.loads(path.read_bytes()))
