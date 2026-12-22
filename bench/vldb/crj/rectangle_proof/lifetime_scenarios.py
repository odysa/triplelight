"""Deterministic release scheduling with unknown sharing on priced matching cells."""
from dataclasses import dataclass
from fractions import Fraction

from .lifetime_pairing import _inverse
from .lifetime_shared import Allocation, Shared


@dataclass(frozen=True)
class Product:
    """Symmetric first-visit prices, fixed retention and equal optional pair tickets."""
    mask: tuple
    seed: int
    keep: int
    ticket: int
    fixed: int = 0

    def __post_init__(self):
        _inverse(self.mask)
        prices = self.seed, self.keep, self.ticket, self.fixed
        if (not all(isinstance(x, int) for x in prices) or min(prices) < 0
                or self.keep > self.seed or self.ticket == 0):
            raise ValueError("need a positive integer ticket and valid integer fees")

    @property
    def n(self):
        return len(self.mask)

    def _objects(self, scale, premiums):
        seed, kept = scale*self.seed, scale*self.keep
        for i, j in enumerate(self.mask):
            if seed:
                yield Allocation(seed, kept, ((i, 0),), (i,))
                yield Allocation(seed, kept, ((0, i),), (), (i,))
            private = premiums[j]
            shared = scale*self.ticket-private
            if private:
                yield Allocation(private, 0, ((i, j),), (i,))
                yield Allocation(private, 0, ((i, j),), (), (j,))
            if shared:
                yield Allocation(shared, 0, ((i, j),), (i,), (j,))

    def instance(self, premiums, scale=1):
        return Shared(self.n, self.n, self._objects(scale, premiums))

    def optimum(self, split):
        values = [self.ticket*((split >> j) & 1) for j in range(self.n)]
        return self.fixed+self.instance(values).exact()

    def trace(self, word):
        """Full-sharing peak and trial price at the first release of each pair."""
        n, s, p, r = self.n, self.seed, self.ticket, self.keep
        if len(word) != 2*n or word.count("r") != n or word.count("c") != n:
            raise ValueError("invalid release order")
        active = [False]*n
        opening = [None]*n
        rows = cols = live = high = 0
        for step in word:
            if step == "r":
                j = self.mask[rows]
                rows += 1
            else:
                j = cols
                cols += 1
            depth = rows+cols
            if rows and cols:
                fixed = 2*n*s-(depth-1)*(s-r)
            else:
                fixed = (n+1)*s+(depth-1)*r
            paid = self.fixed+fixed+(live+int(not active[j]))*p
            high = max(high, paid)
            if not active[j]:
                opening[j] = paid
                live += 1
            else:
                live -= 1
            active[j] = not active[j]
        return high, opening


class Scenarios:
    """One optimum for full sharing and one for each potentially expensive failure."""
    def __init__(self, product):
        self.p = product
        base = product.instance([0]*product.n)
        variable = base.exact()
        self.base = product.fixed+variable
        self.single = [self.base]*product.n
        self.screened = 0
        _, opening = product.trace(base.word(variable))
        for pattern in ("rc", "cr"):
            peak, trial = product.trace(pattern*product.n)
            if peak == self.base:
                opening = list(map(min, opening, trial))
        for i, exposure in enumerate(opening):
            if exposure+product.ticket <= self.base:
                self.screened += 1
            else:
                self.single[i] = product.optimum(1 << i)

    def price(self, word, *, relative=False):
        high, opening = self.p.trace(word)
        prices = [(high, self.base)]
        prices.extend((start+self.p.ticket, target)
                      for start, target in zip(opening, self.single, strict=True))
        if relative:
            return max(Fraction(x, y) for x, y in prices)
        return max(x-y for x, y in prices)

    def regret(self):
        premiums = [self.p.ticket+self.base-v for v in self.single]
        adjusted = self.p.instance(premiums)
        value = adjusted.exact()
        return value+self.p.fixed-self.base, adjusted.word(value)

    def ratio(self):
        # Distinct ratios differ by at least 1/U². A slightly finer grid preserves the optimum.
        scale = max(self.single)**2+1

        def within(test):
            premiums = [max(0, self.p.ticket*scale-test*(v-self.base)) for v in self.single]
            adjusted = self.p.instance(premiums, scale)
            return adjusted.word(test*self.base-scale*self.p.fixed)

        low, high = scale, 2*scale
        while low < high:
            test = (low+high)//2
            if within(test) is None:
                low = test+1
            else:
                high = test
        word = within(low)
        return self.price(word, relative=True), word
