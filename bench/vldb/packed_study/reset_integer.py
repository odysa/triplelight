"""Residual storage optimization through integer dual losses and bounded packing."""
from array import array
from collections import Counter
from dataclasses import dataclass

from reset_dual import Dual, separated
from stream_certificate import require


TYPES = 4096
CAPACITY = 400000
STEPS = 32_000_000
TRACE = 12 << 20


@dataclass(frozen=True)
class Boost:
    """The active search costs (a+g)E - bS - gW, leaving inactive debits unchanged."""
    price: Dual
    g: int

    @property
    def a(self):
        return self.price.a+self.g

    @property
    def call(self):
        return self.price.call

    def options(self, word):
        options = self.price.options(word)
        if word >> 45 & 16383:
            m = (word >> 36 & 255)+1
            v = (word >> 45 & 16383)+22+self.call-(word >> 23 & 8191)
            _, _, reward, _ = options[-1]
            options[-1] = (22, self.a*v, reward+self.g*max(v, m*v), 1)
        return options


def blocks(groups, capacity):
    for (cost, gain), n in sorted(groups.items()):
        left = min(n, capacity//cost)
        size = 1
        while left:
            qty = min(left, size)
            yield cost, gain, qty
            left -= qty
            size *= 2


def binary(table, capacity, tape):
    """Solve each multiplicity via powers of two, with one bit per take decision."""
    best = array("Q", [0])*(capacity+1)
    for index, (w, s, n) in enumerate(table):
        cost, gain = w*n, s*n
        pos = index*(capacity+1)
        for j in range(capacity, cost-1, -1):
            candidate = best[j-cost]+gain
            if candidate > best[j]:
                best[j] = candidate
                t = pos+j
                tape[t >> 3] |= 1 << (t & 7)
    result = Counter()
    target = capacity
    for index in range(len(table)-1, -1, -1):
        t = index*(capacity+1)+target
        if tape[t >> 3] >> (t & 7) & 1:
            cost, gain, qty = table[index]
            result[cost, gain] += qty
            target -= cost*qty
            require(target >= 0, "negative traceback")
    return best[-1], result


def residues(groups, cap):
    """Independent bounded transition on each weight residue via sliding maxima."""
    best = array("Q", [0])*(cap+1)
    longest = 1+cap//min(groups, default=(cap+1, 0))[0]
    ages = array("I", [0])*longest
    gains = array("q", [0])*longest
    for (w, s), n in groups.items():
        if w > cap:
            continue
        for r in range(w):
            head = tail = 0
            for k, j in enumerate(range(r, cap+1, w)):
                value = best[j]-k*s
                while head < tail and ages[head] < k-n:
                    head += 1
                while head < tail and gains[tail-1] <= value:
                    tail -= 1
                ages[tail], gains[tail] = k, value
                tail += 1
                best[j] = gains[head]+k*s
    return best[-1]


def items(words, call):
    for i, word in enumerate(words):
        d = word >> 45 & 16383
        if d:
            gain = (word >> 23 & 8191)-22
            weight = (d+call-gain)*((word >> 36 & 255)+1)
            if weight > 0:
                yield i, weight, gain


def solve(words, mask, price, seed, credit, incumbent):
    """Preserve the input mask on fixed ranks. Update unresolved choices only on success."""
    both, baseline = separated(words, price)
    a, b = price.a, price.b
    allowance = b*seed+a*credit+baseline-both
    margin = allowance-b*(incumbent+1)
    stats = dict(seed=seed, credit=credit, incumbent=incumbent, allowance=allowance,
                 margin=margin, upper=max(incumbent, allowance//b))
    if margin < 0:
        return dict(**stats, status="dual")
    groups = Counter()
    fixed, cap = seed, credit
    for _, w, s in items(words, price.call):
        gain = b*s-a*w
        if gain > margin:
            fixed += s
            cap -= w
        elif gain >= -margin:
            groups[w, s] += 1
            if len(groups) > TYPES:
                return dict(**stats, status="type_limit", types=len(groups))
    stats.update(fixed=fixed, capacity=cap, types=len(groups), items=sum(groups.values()))
    if cap < 0:
        stats.update(upper=incumbent)
        return dict(**stats, status="forced_excess")
    if cap > CAPACITY:
        return dict(**stats, status="capacity_limit")
    count = sum(1 for _ in blocks(groups, cap))
    steps = (cap+1)*count
    size = (steps+7)//8
    stats.update(steps=steps, tape=size, chunks=count)
    if steps > STEPS or size > TRACE:
        return dict(**stats, status="transition_limit")
    table = list(blocks(groups, cap))
    value, chosen = binary(table, cap, bytearray(size))
    require(value == residues(groups, cap), "different packing values")
    spent = sum(w*n for (w, _), n in chosen.items())
    require(spent <= cap and sum(s*n for (_, s), n in chosen.items()) == value
            and all(n <= groups[k] for k, n in chosen.items()), "impossible packing")
    for i, w, s in items(words, price.call):
        if b*s-a*w > margin:
            mask[i] = 1
        elif chosen[w, s]:
            mask[i] = 1
            chosen[w, s] -= 1
        else:
            mask[i] = 0
    require(not any(chosen.values()), "unrecovered multiplicity")
    require(fixed+value <= allowance//b, "integer value exceeds price")
    stats.update(upper=max(incumbent, fixed+value))
    return dict(**stats, status="solved", candidate=fixed+value, remaining=cap-spent)
