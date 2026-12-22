"""Three-way comparison budgets, rank masks, byte layouts and weighted optima."""

from functools import lru_cache
from random import Random
from unittest import TestCase

from . import role_regret as regret, role_regret_profile as prior
from . import role_selective as model, role_selective_table as table
from . import role_selective_profile as profile, role_selective_hindsight as hindsight
from .test_role_regret import incumbent


@lru_cache(maxsize=None)
def enumerate_depths(m):
    if m == 0:
        return ((),)
    result = []
    for i in range(m):
        for left in enumerate_depths(i):
            for right in enumerate_depths(m-1-i):
                result.append(tuple(x+1 for x in left+(0,)+right))
    return result


def trace(book, size, unseen, active, x):
    before = incumbent(size, active, x)
    if len(active) <= 2:
        return before
    lo, hi = min(active), max(active)
    n, m = hi-min(unseen)+1, hi-lo+1
    node = book.root(n, m)
    if node is None:
        y = max(0, min(2*m, x-2*lo))
        return *before[:2], prior.gap(regret.clipped(n, m), y)
    base, width, comparisons = lo, m, 0
    while width:
        comparisons += 1
        p, a, b = book.pivot(width, node)
        r = base+p
        if x < 2*r+1:
            width, node = p, a
        elif x > 2*r+1:
            base, width, node = r+1, width-p-1, b
        else:
            return r if r in active else None, r+1 if r < hi else size, comparisons
    return None, base if base <= hi else size, comparisons


class Selective(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pool, cls.profile = model.shapes()
        cls.books = [table.Table(table.encode(cls.pool, dense), dense) for dense in (False, True)]

    def test_layout(self):
        for book in self.books:
            self.assertEqual(table.audit(self.pool, book.buf, book.dense)["bytes"], len(book.buf))
        self.assertEqual(dict(self.profile["slack"]), {0: 1688, 1: 5793, 2: 520})
        self.assertEqual(model.address(11, 9), 0)
        self.assertEqual(model.address(128, 127), table.ROOTS-1)
        self.assertEqual(model.select(47, 37).low, 3)
        self.assertEqual(model.select(11, 9).slack, 1)

    def test_ordered_holes(self):
        rnd = Random(928337)
        for _ in range(5000):
            size = rnd.randint(3, 128)
            unseen = {i for i in range(size) if rnd.randrange(3)}
            cut = rnd.randint(0, size)
            active = {i for i in unseen if i >= cut}
            x = rnd.randint(2*cut, 2*size)
            reference = incumbent(size, active, x)
            first, second = (trace(book, size, unseen, active, x) for book in self.books)
            self.assertEqual(first, second)
            self.assertEqual(first[:2], reference[:2])
            self.assertLessEqual(first[2], min(reference[2]+2, incumbent(size, unseen, x)[2]))

    def test_exterior_and_interior(self):
        for n, m in ((11, 9), (47, 37), (128, 73), (128, 127), (128, 9)):
            d, f, c = prior.paths(n, m)
            for y in range(2*m+1):
                first, second = (profile.walk(book, n, m, y) for book in self.books)
                self.assertEqual(first, second)
                value = first[0] or prior.gap(c, y)
                self.assertLessEqual(value, min(prior.gap(d, y+2*(n-m)),
                                                prior.gap(f, y)+2, prior.gap(c, y)+2))

    def test_hindsight(self):
        rnd = Random(7391)
        for m in range(1, 9):
            forest = enumerate_depths(m)
            for _ in range(16):
                freq = tuple(rnd.randrange(6) for _ in range(2*m+1))
                limits = tuple(x+rnd.randrange(3) for x in rnd.choice(forest))
                exact = min(sum(count*prior.gap(v, y) for y, count in enumerate(freq))
                            for v in forest if all(a <= b for a, b in zip(v, limits, strict=True)))
                self.assertEqual(hindsight.optimum(freq, limits), exact)
