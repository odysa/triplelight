"""Exact prices for finite forward output, using compulsory bytes at run departures."""
from collections import deque
from dataclasses import dataclass
from hashlib import sha256
from itertools import accumulate
from math import gcd

from output_schedule import POOL
from pool_bound import SCALE as CUT_SCALE, query
from stream_certificate import require

SCALE = 1 << 46
MODES = ("bytes", "quadratic", "terminal")


@dataclass(frozen=True)
class Point:
    value: int
    runs: int
    live: list
    excess: int


def insert(lines, new, arguments):
    """The switch from a to b occurs at their crossing or at a's expiry."""
    while len(lines) >= 2:
        a, b = lines[-2], lines[-1]
        if (b[1]-a[1])*(new[0]-b[0]) < (new[1]-b[1])*(b[0]-a[0]):
            break
        if a[3] is not None and new[1]-b[1] > (new[0]-b[0])*arguments[a[3]]:
            # The predecessor may expire before the new line reaches b.
            break
        lines.pop()
    lines.append(new)


class Problem:
    """Prices apply to earlier pending bytes just before each arriving frame."""

    def __init__(self, trace, budget=POOL, capped=False):
        self.trace = trace
        n = len(trace.sizes)
        divisor = gcd(*trace.sizes) or 1
        self.budget = budget // divisor * divisor
        self.capacity = n - len(trace.edges()) + len(trace.chunks(budget))
        self.events = [0] * n
        self.active = [0] * n
        self.chains = 0
        self.end = [None]*n
        self.before = [0]*n
        right = weight = window = 0
        for i, t in enumerate(trace.arrival):
            if not i or trace.arrival[i-1] > t:
                weight = 0
            self.before[i] = weight
            weight += trace.sizes[i]
            if capped:
                while (right < n and (right == i or trace.arrival[right-1] < trace.arrival[right])
                       and window+trace.sizes[right] <= budget):
                    window += trace.sizes[right]
                    right += 1
                if right < n and trace.arrival[right-1] < trace.arrival[right]:
                    self.end[i] = right
                window -= trace.sizes[i]
            self.events[t] = trace.sizes[i]
            if i+1 < n and t < trace.arrival[i+1]:
                self.active[t] = trace.sizes[i]
            else:
                self.chains += 1
        self.unpriced = self.capacity if capped else self.chains

    def arrivals(self, mode):
        require(mode in MODES, "invalid departure mode")
        return self.active if mode == "terminal" else self.events

    def limit(self, mode, scale=SCALE):
        debit = 2*self.budget*sum(self.arrivals(mode))
        return (len(self.events)-self.unpriced)*scale // debit if debit else 0

    def point(self, mode, price, fixed=None, scale=SCALE):
        """Integer envelope. Trace back and reprice the minimizing split."""
        n = len(self.events)
        if fixed is None:
            fixed = [0]*n
        require(len(fixed) == n and all(type(x) is int and x >= 0 for x in fixed)
                and type(price) is int and price >= 0 and type(scale) is int and scale > 0,
                "invalid prices")
        arrivals = self.arrivals(mode)
        q = 0 if mode == "bytes" else price
        tariff = [p + 2*price*a for p, a in zip(fixed, arrivals)]
        prefix = list(accumulate(tariff))
        parent = []
        arrival, widths = self.trace.arrival, self.trace.sizes
        arguments = [prefix[t]+2*q*w for t, w in zip(arrival, self.before)]
        departed = [0]*n
        total = count = 0
        for i, t in enumerate(arrival):
            if not i or arrival[i-1] > t:
                lines = deque([(0, 0, i, self.end[i])])
                weight = charged = 0
                start = i
            x, width = prefix[t], widths[i]
            at = arguments[i]
            while lines[0][3] is not None and lines[0][3] <= i:
                lines.popleft()
            before, intercept, first, _ = query(lines, at)
            weight += width
            charged += width*(x-q*width)
            best = (scale + intercept - before*at + weight*x
                    - charged + q*weight*(weight-2*width))
            parent.append(first)
            if i+1 == n or arrival[i+1] < t:
                total += best
                last = i
                while last >= start:
                    first = parent[last]
                    departed[arrival[last]] = sum(widths[first:last+1])
                    count += 1
                    last = first-1
            else:
                insert(lines, (weight, best+charged+q*weight*weight, i+1, self.end[i+1]), arguments)
        live = []
        pending = area = square = weighted = fixed_cost = 0
        for a, h, z, p in zip(self.events, arrivals, departed, fixed):
            live.append(pending)
            area += 2*h*pending
            square += (a-z)**2
            weighted += 2*(z-a+h)*pending
            fixed_cost += p*pending
            pending += a-z
            require(pending >= 0 and z >= a-h, "impossible departure")
        require(pending == 0 and area+square == weighted, "bad quadratic identity")
        penalty = area if mode == "bytes" else weighted
        require(total == count*scale + fixed_cost + price*penalty, "incorrect traceback")
        return Point(total-self.budget*sum(tariff), count, live,
                     penalty-2*self.budget*sum(arrivals))

    def search(self, mode, scale=SCALE):
        """Best scalar multiplier over the whole integer domain."""
        best = self.unpriced*scale, 0
        lo, hi = 1, self.limit(mode, scale)
        while lo <= hi:
            price = (lo+hi)//2
            step = self.point(mode, price, scale=scale)
            if step.value > best[0]:
                best = step.value, price
            if step.excess > 0:
                lo = price+1
            elif step.excess < 0:
                hi = price-1
            else:
                break
        return best

    def joint(self, observed, rounds=40, *, fixed_only=False):
        """Search for extra nonnegative time prices in the terminal relaxation."""
        n = len(self.events)
        if fixed_only:
            initial, price = self.unpriced*CUT_SCALE, 0
            prices = [observed*CUT_SCALE//(self.budget*max(1, n))]*n
        else:
            initial, price = self.search("terminal", CUT_SCALE)
            prices = [0]*n
        value, witness, selected, chosen = initial, [0]*n, 0, price
        # Rescale the departure dimension by the squared norm of its
        # naive contribution to time prices. Every iterate is a valid bound.
        weight = max(1, 4*sum(x*x for x in self.active))
        factor, denominator = 3, 2
        for i in range(1, rounds+1):
            point = self.point("terminal", price, prices, CUT_SCALE)
            require(point.value <= observed*CUT_SCALE, "infeasible bound")
            if point.value > value:
                value, witness, selected, chosen = point.value, prices, i, price
            grad = [x-self.budget if p or x > self.budget else 0
                    for p, x in zip(prices, point.live)]
            extra = point.excess if not fixed_only and (price or point.excess > 0) else 0
            norm = weight*sum(x*x for x in grad)+extra**2
            if not norm or value > (observed-1)*CUT_SCALE:
                break
            a, b = (observed*CUT_SCALE-point.value)*factor, norm*denominator
            prices = [max(0, min(CUT_SCALE, p+a*weight*x//b)) for p, x in zip(prices, grad)]
            price = max(0, price+a*extra//b)
            factor *= 23
            denominator *= 25
        require(value == self.point("terminal", chosen, witness, CUT_SCALE).value,
                "witness changed")
        digest = sha256()
        for x in witness:
            digest.update(x.to_bytes(8, "little"))
        return dict(value=value, scale=CUT_SCALE, price=chosen, step=selected,
                    cut_sum=sum(witness), cut_sha256=digest.hexdigest(),
                    lower=max(self.capacity, -(-value//CUT_SCALE)))
