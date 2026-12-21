"""Reset shared literal coordinates only when all live narrow cursors are widened."""

from fractions import Fraction

from .role_admission import Admission
from .role_costs import require


class Epochs:
    """An exact arithmetic reference. Callers own cursor contents and re-encoding."""

    def __init__(self, width, bound=None):
        require(0 <= width < 64, "width")
        self.width = width
        self.q = width+2
        self.fixed = bound
        self.live = {}
        self.wide = set()
        self.weight = self.peak = self.paid = self.resets = 0
        self._start()

    def _start(self):
        self.bound = Fraction(self.peak, self.q) if self.fixed is None else self.fixed
        self.local = Admission(self.width, self.bound)
        self.spent = 0

    def open(self, cursor, cost=1):
        require(cursor not in self.live and cost > 0, "invalid cursor")
        self.live[cursor] = cost
        self.weight += cost
        self.peak = max(self.weight, self.peak)

    def retire(self, cursor):
        self.wide.discard(cursor)
        self.weight -= self.live.pop(cursor)

    def visit(self, cursor, x):
        """Return code, cursors to widen and the decoder needed to read their old codes."""
        cost = self.live[cursor]
        decoder = self.local.code
        if cursor in self.wide:
            return None, (), decoder
        value = self.local.visit(x, cost)
        if value is not None:
            return value, (), decoder
        if not self.local.broken and self.spent+cost <= self.q*self.bound:
            self.spent += cost
            convert = (cursor,)
        else:
            convert = tuple(k for k in self.live if k not in self.wide)
            self.resets += 1
            self._start()
        self.wide.update(convert)
        self.paid += sum(self.live[k] for k in convert)
        return None, convert, decoder


def additive(width, ratio, *, randomized):
    """Lower-bound coefficient on the total live weight limit."""
    require(1 <= width < 64 and ratio >= width, "lower-bound parameters")
    if randomized:
        alpha = Fraction(width*width//4, width*width)
        return 1/(4*(Fraction(ratio, width)+alpha))
    return Fraction(width, ratio+width)
