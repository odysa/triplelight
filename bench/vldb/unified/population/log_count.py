"""Enclose logarithms of counts using integer fixed point.

All intervals are closed and measured in 10^-70 nats. A float suggests
a tilt. Only integer arithmetic and correctly rounded decimal logarithms
enter the certificate. See occupancy.md for the coefficient bound.
"""

from dataclasses import dataclass
from decimal import Context, Decimal
from functools import lru_cache
import math

SCALE = 10**70
_CONTEXT = Context(prec=100)
_BUCKETS = 1 << 112


def ceildiv(n, d):
    return -(-n // d)


@dataclass(frozen=True)
class Log:
    lo: int
    hi: int

    def __post_init__(self):
        if self.lo > self.hi:
            raise ArithmeticError("empty interval")

    def __add__(self, other):
        return Log(self.lo + other.lo, self.hi + other.hi)

    def __sub__(self, other):
        return Log(self.lo - other.hi, self.hi - other.lo)

    def times(self, n):
        if n < 0:
            raise ValueError("negative count")
        return Log(n * self.lo, n * self.hi)

    def bits(self):
        if self.lo < 0:
            raise ValueError("need nonnegative log count")
        return [self.lo // ln(2).hi, ceildiv(self.hi, ln(2).lo)]


ZERO = Log(0, 0)


@lru_cache(maxsize=4096)
def ln(n):
    if n == 1:
        return ZERO
    if not 1 < n < 10**1000:
        raise ValueError("log input outside certified range")
    value = _CONTEXT.ln(Decimal(n))
    ticks = int(_CONTEXT.scaleb(value, 70))
    return Log(ticks - 1, ticks + 2)


@lru_cache(maxsize=4096)
def factorial(n):
    if n <= 256:
        return ln(math.factorial(n))

    # Enclose the change of the log factorial remainder from the
    # exact value at 256. See telescoping.md for the difference proof.
    def correction(k):
        a = SCALE * (30 * k * k - 1)
        b = 360 * k**3
        return Log(a // b, ceildiv(a, b))

    delta = correction(n) - correction(256)
    tail = ceildiv(SCALE, 1260 * 256**5)
    v = ln(n).times(2 * n + 1) - ln(256).times(513)
    drift = (n - 256) * SCALE
    return factorial(256) + Log(
        v.lo // 2 - drift + delta.lo - tail, ceildiv(v.hi, 2) - drift + delta.hi
    )


def choose(n, k):
    if not 0 <= k <= n:
        raise ValueError("infeasible subset")
    if min(k, n - k) <= 8:
        return ln(math.comb(n, k))
    return factorial(n) - factorial(k) - factorial(n - k)


def _tilt(a, b, n, free):
    # t = b*p. The conditional binomial mean grows from 1 to b.
    # Bisection errors only change how wide the final interval can be.
    low, high = 0.0, n / (a + free)
    for _ in range(70):
        t = (high + low) * 0.5
        if t <= low or t >= high:
            break
        if t / b >= 1 or free * t + a * t / -math.expm1(b * math.log1p(-t / b)) >= n:
            high = t
        else:
            low = t
    num, den = high.as_integer_ratio()
    return max(1, min(SCALE - 1, (num * SCALE) // (den * b)))


def _at_least_one(p, b):
    # 1-(1-p)^b in fixed point. Enclose each multiplication.
    lo = hi = SCALE
    left = right = SCALE - p
    while b:
        if b & 1:
            lo = lo * left // SCALE
            hi = ceildiv(hi * right, SCALE)
        left = left * left // SCALE
        right = ceildiv(right * right, SCALE)
        b >>= 1
    return SCALE - hi, SCALE - lo


def _loss(a, b, free, p, d, e, displacement):
    """Bound minus log of an atom via variance, with the trial tilt displacement."""

    # A positive-conditioned row has mean m = b*p/D and
    # variance m*(1+(b-1)*p-m). At fixed p this decreases in m
    # whenever m>=max(1,b*p). Clamp D to the known upper bound b*p.
    def conditional(mass):
        return a * b * p * ((SCALE + (b - 1) * p) * mass - b * p * SCALE)

    e = min(e, b * p)
    raw = free * b * p * (SCALE - p)
    lo = max(0, conditional(d) // (d * d) + raw // SCALE)
    hi = ceildiv(conditional(e), e * e) + ceildiv(raw, SCALE)
    lower = ln(4 * lo + SCALE) - ln(4 * SCALE)
    centered = ln(SCALE + 2 * lo) - ln(SCALE + 2 * displacement)
    upper = ln(18 * (12 * hi + SCALE)) - ln(12 * SCALE)
    return Log(max(0, lower.lo // 2, centered.lo // 2), ceildiv(upper.hi, 2))


@lru_cache(maxsize=4096)
def occupied(a, b, n, free=0):
    """Size-n subsets with b cells per row, a required and free optional rows."""
    cells = (a + free) * b
    if not (free >= 0 and 1 <= a <= n <= cells):
        raise ValueError("invalid occupancy counts")
    if n == a:
        return ln(b).times(a)
    if n == cells:
        return ZERO
    if a == 1 and free == 0:
        return choose(b, n)
    p = _tilt(a, b, n, free)
    d, e = _at_least_one(p, b)
    log_mass = Log(ln(d).lo, ln(e).hi) - ln(SCALE)
    log_p, log_q = ln(p) - ln(SCALE), ln(SCALE - p) - ln(SCALE)
    price = log_mass.times(a) - log_p.times(n) - log_q.times(cells - n)
    # Moving from the tilted mean to n costs at most ln(cells*SCALE) per step.
    slope = max(
        ceildiv(abs(a * b * p * SCALE + (free * b * p - n * SCALE) * t), t)
        for t in (d, e)
    )
    gap = slope * (cells * SCALE).bit_length()
    loss = _loss(a, b, free, p, d, e, slope)
    return Log(max(0, price.lo - gap - loss.hi), price.hi - loss.lo)


@lru_cache(maxsize=4096)
def onto(n, a, free=0):
    """Log number of words on a+free letters that use every required letter."""
    if not (1 <= a <= n <= 2**32 and 0 <= free <= 2**32):
        raise ValueError("invalid word shape")
    if a == 1 and free == 0:
        return ZERO
    if n == a:
        return factorial(n)
    if n <= 128 and (a + free).bit_length() * n < 3000:
        return ln(
            sum((-1) ** j * math.comb(a, j) * (a + free - j) ** n for j in range(a + 1))
        )
    slots = _BUCKETS
    labelled = occupied(a, slots, n, free) + factorial(n) - ln(slots).times(n)
    # Assign a slot independently to each arrival. A repeated pair is
    # possible only if some two of n slot draws agree.
    pairs = n * (n - 1) // 2
    correction = ln(slots) - ln(slots - pairs)
    return Log(
        max(0, labelled.lo), min(ln(a + free).hi * n, labelled.hi + correction.hi)
    )


def _union_mass(u, sizes):
    # D = 1 - product(1 - D*k/u). At the root, every set has the
    # requested expected size. Use outward rounding for the product.
    denom = u * SCALE
    low, high = 0, SCALE
    while True:
        trial = (low + high) // 2
        qmin = qmax = SCALE
        for k in sizes:
            numerator = denom - k * trial
            qmin = qmin * numerator // denom
            qmax = ceildiv(qmax * numerator, denom)
        below, above = SCALE - qmax, SCALE - qmin
        if below <= trial <= above or high - low <= 1:
            if below <= 0 or trial <= 0:
                raise ArithmeticError("no interior union mass")
            return trial, below, above
        if trial < below:
            low = trial
        else:
            high = trial


@lru_cache(maxsize=4096)
def _binomial_atom(r, s):
    """Natural log of P[Binomial(r+s, r/(r+s)) = r]."""
    return choose(r + s, r) + ln(r).times(r) + ln(s).times(s) - ln(r + s).times(r + s)


def coverage_capacity(u, sizes):
    """Tighten a tuple-of-sets count via successive univariate extraction."""
    n = sum(sizes)
    if not sizes or not 0 < min(sizes) <= max(sizes) < u < n <= 2**32:
        raise ValueError("expected interior covering counts")
    d, lo, hi = _union_mass(u, sizes)
    occupied_fraction = Log(ln(lo).lo, ln(hi).hi) - ln(SCALE)
    price = occupied_fraction.times(u)
    denom = u * SCALE
    # The largest set is extracted last. Only the sum of log atoms
    # depends on its position, so one distinguished index suffices.
    last = max(range(len(sizes)), key=sizes.__getitem__)
    for i, k in enumerate(sizes):
        x = d * k
        price = (
            price
            + (ln(denom) - ln(x)).times(k)
            + (ln(denom) - ln(denom - x)).times(u - k)
        )
        r = min(k, n - u) if i == last else k
        price += _binomial_atom(r, u - k)
    # All components of the gradient have the same sign. Its
    # 1-norm is n*abs(d/mass-1), with mass in [lo,hi].
    slope = max(ceildiv(abs(d - v) * n * SCALE, v) for v in (lo, hi))
    # The two-set lower endpoint is exact. Otherwise the conditional
    # atom ratios telescope to at most (u / largest_size)^2.
    gap = ZERO if len(sizes) == 2 else (ln(u) - ln(sizes[last])).times(2)
    return Log(max(0, price.lo - slope * (denom * u).bit_length()), price.hi + gap.hi)
