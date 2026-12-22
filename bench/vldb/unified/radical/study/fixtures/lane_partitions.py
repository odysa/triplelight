"""All invariant interval decompositions and all tiny orientation frontiers."""

from collections import Counter
from itertools import permutations
from math import factorial
from random import Random


def parallel(p):
    """Eligible deleted boundaries grouped by the cycle of their left endpoints."""
    seen = set()
    choices = []
    for x in range(len(p)):
        if x in seen:
            continue
        group = set()
        j = x
        while j not in group:
            group.add(j)
            j = p[j]
        assert j == x and not seen & group
        seen.update(group)
        if all(i+1 < len(p) and p[i+1] == p[i]+1 for i in group):
            choices.append(group)
    return choices


def valid(p, omitted):
    """Require each whole source interval to match one whole target interval."""
    n = len(p)
    starts = [0]+[i for i in range(1, n) if not (omitted >> (i-1)) & 1]+[n]
    spans = dict(zip(starts, starts[1:]))
    for a, b in spans.items():
        if spans.get(p[a]) != p[a]+b-a:
            return False
        if any(p[x] != p[a]+x-a for x in range(a, b)):
            return False
    return True


def check_structures():
    tests = feasible = 0
    for n in range(1, 8):
        count = Counter()
        for p in permutations(range(n)):
            masks = {0}
            for group in parallel(p):
                count[len(group)] += 1
                erase = sum(1 << i for i in group)
                masks |= {m | erase for m in masks}
            actual = {m for m in range(1 << (n-1)) if valid(p, m)}
            assert masks == actual
            tests += 1 << (n-1)
            feasible += len(actual)
        for k in range(1, n//2+1):
            assert count[k] * k == factorial(n-k)
    assert not parallel((1, 2, 3, 4, 0))
    print("partitions", tests, "valid", feasible)


def minimum_loss(costs):
    """Enumerate every consecutive segmentation, with independent signs per gap."""
    w = len(costs)
    best = {}
    for mask in range(1 << (w-1)):
        ends = [0]+[i for i in range(1, w) if mask >> (i-1) & 1]+[w]
        price = 0
        for lo, hi in zip(ends, ends[1:]):
            for local in zip(*costs[lo:hi]):
                price += min(map(sum, zip(*local)))
        count = len(ends)-1
        best[count] = min(price, best.get(count, price))
    return best


def dynamic(costs):
    g = len(costs[0])
    w = len(costs)
    prefix = [[0]*g]
    base = 0
    for lane in costs:
        prefix.append([d+a-b for d, (a, b) in zip(prefix[-1], lane)])
        base += sum(a+b for a, b in lane)
    def weight(lo, hi):
        return sum(abs(a-b) for a, b in zip(prefix[hi], prefix[lo]))

    scores = [{0: 0}]
    for i in range(1, w+1):
        scores.append({})
        for j in range(i):
            gain = weight(j, i)
            for k, v in scores[j].items():
                scores[i][k+1] = max(scores[i].get(k+1, 0), v+gain)
    return {k: (base-total)//2 for k, total in scores[-1].items()}


def zero_loss_count(costs):
    cuts = 1
    signs = [0]*len(costs[0])
    for lane in costs:
        here = [(a > b)-(a < b) for a, b in lane]
        if any(a*b < 0 for a, b in zip(signs, here)):
            signs = here
            cuts += 1
        else:
            signs = [a or b for a, b in zip(signs, here)]
    return cuts


def check_prices():
    rng = Random(0xAC3F5234)
    panels = 0
    for width in range(1, 9):
        for gaps in range(1, 5):
            for _ in range(64):
                costs = [[(rng.randrange(5), rng.randrange(5)) for _ in range(gaps)]
                         for _ in range(width)]
                values = minimum_loss(costs)
                assert dynamic(costs) == values
                assert min(k for k, x in values.items() if x == values[width]) == zero_loss_count(costs)
                panels += 1
    # An ordinary scalar multiplier of the block count misses a budget optimum.
    alternate = [[(0, 3)], [(4, 0)], [(0, 3)]]
    assert dynamic(alternate) == {1: 4, 2: 3, 3: 0}
    print("orientation_frontiers", panels, "greedy", panels)


if __name__ == "__main__":
    check_structures()
    check_prices()
