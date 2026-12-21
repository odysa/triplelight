"""Integer lower bounds for forward output with a shared limit on live bytes."""
from collections import deque
from hashlib import sha256
from itertools import accumulate

from output_schedule import POOL
from stream_certificate import require

SCALE = 1 << 48


def push(lines, new):
    """Maintain lower envelope of intercept minus increasing weight times x."""
    while len(lines) >= 2:
        a, b = lines[-2], lines[-1]
        if (b[1]-a[1])*(new[0]-b[0]) < (new[1]-b[1])*(b[0]-a[0]):
            break
        lines.pop()
    lines.append(new)


def query(lines, price):
    while len(lines) >= 2:
        a, b = lines[0], lines[1]
        if a[1] - price*a[0] < b[1] - price*b[0]:
            break
        lines.popleft()
    return lines[0]


def dual(trace, prices, budget=POOL):
    """Exact relaxed Lagrangian for mandatory prefix retention.

    The price at t is paid on every byte still buffered after event t.
    Segment capacity, page rounding, fragmentation and slot counts are
    relaxed. Only demands of consecutive, increasing rank chains can join.
    """
    require(len(prices) == len(trace.sizes) and
            all(type(p) is int and p >= 0 for p in prices), "invalid time prices")
    prefix = list(accumulate(prices, initial=0))
    arrival = trace.arrival
    parent = []
    change = [0]*len(arrival)
    total = count = 0
    for i, time in enumerate(arrival):
        if i == 0 or arrival[i-1] > time:
            weight = prepaid = 0
            start = i
            lines = deque([(0, 0, i)])
        x = prefix[time]
        width = trace.sizes[i]
        weight += width
        prepaid += width*x
        previous, intercept, begins = query(lines, x)
        best = intercept + (weight-previous)*x + SCALE - prepaid
        parent.append(begins)
        push(lines, (weight, best+prepaid, i+1))
        change[time] += width
        if i+1 == len(arrival) or arrival[i+1] < time:
            total += best
            last = i
            while last >= start:
                first = parent[last]
                change[arrival[last]] -= sum(trace.sizes[first:last+1])
                count += 1
                last = first-1
    live = list(accumulate(change))
    require(all(x >= 0 for x in live) and (not live or live[-1] == 0)
            and count*SCALE + sum(x*p for x, p in zip(live, prices)) == total,
            "incorrect relaxed traceback")
    return total-budget*prefix[-1], live


def improve(trace, upper, rounds=40, budget=POOL):
    """Search for a witness. The proof uses only the returned nonnegative prices."""
    n = len(trace.sizes)
    prices = [upper*SCALE//(budget*max(1, n))]*n
    best, witness, selected = 0, [0]*n, 0
    factor, denominator = 3, 2
    for i in range(1, rounds+1):
        lower, live = dual(trace, prices, budget)
        require(lower <= upper*SCALE, "dual exceeds feasible writes")
        if lower > best:
            best, witness, selected = lower, prices, i
        gradient = [x-budget if x > budget or p else 0 for x, p in zip(live, prices)]
        norm = sum(d*d for d in gradient)
        if not norm or lower > (upper-1)*SCALE:
            break
        a, b = (upper*SCALE-lower)*factor, norm*denominator
        prices = [min(SCALE, max(0, p + a*d//b)) for p, d in zip(prices, gradient)]
        factor *= 23
        denominator *= 25
    return witness, selected


def certify(trace, upper, rounds=40, budget=POOL):
    base = len(trace.sizes) - len(trace.edges()) + len(trace.chunks(budget))
    if base == upper:
        prices, selected = [0]*len(trace.sizes), 0
    else:
        prices, selected = improve(trace, upper, rounds, budget)
    value, _ = dual(trace, prices, budget)
    minimum = max(base, -(-value//SCALE))
    require(minimum <= upper, "impossible lower bound")
    digest = sha256()
    for price in prices:
        digest.update(price.to_bytes(8, "little"))
    return dict(capacity=base, numerator=value, scale=SCALE, lower=minimum, observed=upper,
                iteration=selected, total_price=sum(prices), prices_sha256=digest.hexdigest())
