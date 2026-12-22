"""Literal probes over every small unseen set and complete dyadic lower families."""

from functools import lru_cache
from unittest import TestCase

from . import role_regret as model


@lru_cache(maxsize=None)
def plan(n, m, hard):
    return model.choose(n, m, False, hard)


def incumbent(width, live, x):
    if not live:
        return None, width, 0
    lo, hi = min(live), max(live)
    if x <= 2*lo+1:
        return (lo, lo+1, 1) if x % 2 and x == 2*lo+1 else (None, lo, 1)
    if lo == hi:
        return None, width, 1
    if x >= 2*hi+1:
        return (hi if x == 2*hi+1 else None), width, 2
    if len(live) == 2:
        return None, hi, 2
    i, j, cost = lo+1, hi, 2
    while i < j:
        mid = (i+j)//2
        cost += 1
        if x == 2*mid+1:
            return (mid if mid in live else None), mid+1, cost
        if x < 2*mid+1:
            j = mid
        else:
            i = mid+1
    return None, i, cost


def trial(width, unseen, live, x, hard):
    if len(live) <= 2:
        return incumbent(width, live, x)
    lo, hi = min(live), max(live)
    _, pivots = plan(hi-min(unseen)+1, hi-lo+1, hard)
    i, j, k, cost = lo, hi+1, 0, 0
    while i < j:
        middle = i+pivots[k]
        cost += 1
        k += 1
        if x == 2*middle+1:
            return (middle if middle in live else None), (width if middle == hi else middle+1), cost
        if x < 2*middle+1:
            j = middle
        else:
            k += middle-i
            i = middle+1
    return None, (width if i > hi else i), cost


class Search(TestCase):
    def test_masked_gaps(self):
        for n in range(1, 10):
            for mask in range(1 << n):
                unseen = {i for i in range(n) if mask & (1 << i)}
                for p in range(n+1):
                    live = {j for j in unseen if j >= p}
                    for x in range(2*p, 2*n+1):
                        d = incumbent(n, unseen, x)
                        f = incumbent(n, live, x)
                        self.assertEqual(d[0], f[0])
                        for hard in (False, True):
                            found = trial(n, unseen, live, x, hard)
                            self.assertEqual(found[:2], f[:2])
                            self.assertLessEqual(found[2], min(d[2]+(0 if hard else 2), f[2]+2))

    def test_asymmetric_family(self):
        for k in range(2, 14):
            n = (1 << k)+1
            for fixed in (True, False):
                a, b = model.contracts(n, n-1, fixed)
                for slack in range(k+2):
                    regret = model.excess(model.caps(a, b, slack))
                    for beta in range(5):
                        self.assertEqual(regret <= beta, model.tight(k, beta, beta+slack, fixed))

    def test_ceiling(self):
        for k in range(2, 12):
            n = (1 << k)+1
            for fixed in (True, False):
                a, b = model.contracts(n, n-1, fixed)
                xy, denominator = model.coordinates(model.caps(a, b, 0))
                self.assertEqual(xy[-1]*(1 if fixed else 4),
                                 denominator*(k-1 if fixed else k+2))
                self.assertEqual(model.excess(model.caps(a, b, 0)), model.ceiling(n, fixed))

    def test_clipping(self):
        a, b = model.contracts(67, 65, False)
        clipped = model.clipped(67, 65)
        self.assertEqual(max(x-y for x, y in zip(clipped, b, strict=True)), 6)
        self.assertLessEqual(model.no_loss(a, b), 2)
        self.assertEqual(model.no_loss(*model.contracts(67, 65, True)), 6)

    def test_safe_table(self):
        from . import role_safe_table as table

        raw = table.generate()
        self.assertEqual(len(raw), 88977)
        with self.assertRaisesRegex(ValueError, "length"):
            table.verify(raw[:-1])
        with self.assertRaisesRegex(ValueError, "bad node"):
            table.verify(bytes(2) + raw[2:])
        with self.assertRaisesRegex(ValueError, "sentinel"):
            table.verify(raw[:table.HEAD] + b"\1" + raw[table.HEAD+1:])
        self.assertEqual(table.address(128, 128), table.HEAD-2)
