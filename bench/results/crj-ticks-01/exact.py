"""Original cap-two schedule, with exact radical values and no timeline."""
from dataclasses import dataclass
from functools import total_ordering
from clock import Edge, Event


@total_ordering
@dataclass(frozen=True, slots=True)
class Rad:
    """(a + b sqrt(2)) / sqrt(2)^h. Constructors here use the reduced form."""
    a: int
    b: int = 0
    h: int = 0

    @staticmethod
    def make(a, b, h):
        if a == b == 0:
            return ZERO
        while h and a % 2 == 0:
            a, b, h = b, a//2, h-1
        return Rad(a, b, h)

    def aligned(self, h):
        shift, odd = divmod(h-self.h, 2)
        a, b = (2*self.b, self.a) if odd else (self.a, self.b)
        return a << shift, b << shift

    def plus(self, other, sign):
        h = max(self.h, other.h)
        a, b = self.aligned(h)
        c, d = other.aligned(h)
        return Rad.make(a + sign*c, b + sign*d, h)

    def __add__(self, other):
        return self.plus(other, 1)

    def __sub__(self, other):
        return self.plus(other, -1)

    def __lt__(self, other):
        x = self-other
        a, b = x.a, x.b
        if a*b >= 0:
            return a+b < 0
        return a*a < 2*b*b if a > 0 else a*a > 2*b*b

    def beta(self):
        return Rad.make(self.a, self.b, self.h+1)

    def discounted(self):
        return Rad.make(2*self.b-self.a, self.a-self.b, self.h+1)


ZERO, ONE, W = Rad(0), Rad(1), Rad(-1, 1)
BETA = ONE.beta()
D = ONE - BETA


class Cell:
    __slots__ = ("edge", "reserve", "first", "unpaid")

    def __init__(self):
        self.edge = Edge(ZERO)
        self.reserve = ONE
        self.first = ZERO
        self.unpaid = None

    def due(self, i):
        if self.reserve > ZERO:
            return self.reserve
        a = self.unpaid[i]
        if self.edge.claimed is None:
            a = min(a, self.unpaid[0]+self.unpaid[1]-D)
        return a

    def pay(self, i, dt):
        if self.reserve > ZERO:
            self.reserve -= dt
            if i == 0:
                self.first += dt
            if self.reserve == ZERO:
                beta_first = self.first.beta()
                self.unpaid = [BETA-beta_first, beta_first]
        else:
            self.unpaid[i] -= dt

    def activate(self):
        if self.unpaid is None or self.edge.claimed is not None:
            return False
        a, b = self.unpaid
        if a+b != D:
            return False
        discount = self.edge.activate().discounted()
        self.unpaid = [a-discount, b] if a >= discount else [ZERO, D-discount]
        return True


def step(left, right):
    """Arguments are (Cell, index) sorted by role. Caller tracks exposure and delivery."""
    pair = left, right
    dt = min(c.due(i) for c, i in pair)
    reserve = sum(1 << j for j, (c, _) in enumerate(pair) if c.reserve > ZERO)
    for c, i in pair:
        c.pay(i, dt)
    if reserve == 3:
        child = int(left[0].reserve > ZERO)
        pair[child][0].edge.attach(pair[1-child][0].edge, dt)
    activated = sum(1 << j for j, (c, _) in enumerate(pair) if c.activate())
    ready = sum(1 << j for j, (c, i) in enumerate(pair) if c.due(i) == ZERO)
    if dt < ZERO or (dt == ZERO and not ready):
        raise ArithmeticError("no transition")
    return Event(dt, reserve, activated, ready)
