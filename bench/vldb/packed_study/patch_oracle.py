#!/usr/bin/env python3
"""Exact offline byte oracle for end-trimmed canonical POS chains.

Physical ranks are numbered 1 through n. A request (l, r, weight)
uses inclusive endpoints. Optional 0 and n+1 are unskippable local
neighbors that block trimming. Their own constant cost is excluded.
"""
from bisect import bisect_left, bisect_right
from collections import Counter
from itertools import accumulate, product

from donor_oracle import LIMIT, REFERENCE, require
from donor_theorem import MAX_DIRECT
from rank_theorem import cost, subchain


def windows(nodes, requests, budget):
    """Counts of windows containing each pair of potential consecutive misses."""
    m = len(nodes)
    events = [[] for _ in nodes]
    for left, right, weight in requests:
        lo, hi = bisect_left(nodes, left), bisect_right(nodes, right)-1
        if lo <= hi:
            events[lo].append((hi, weight))
    endings = [0]*m
    counts, active = [], 0
    for i, row in enumerate(events):
        for j, weight in row:
            endings[j] += weight
            active += weight
        both, count = [], active
        for j in range(i, min(i+budget+2, m)):
            both.append(count)
            count -= endings[j]
        counts.append(both)
        active -= endings[i]
    return counts


def graph(chain, price, requests, budget):
    """Build the DAG on potential misses. Edges jump across pinned ranks."""
    d, direct = chain["lengths"], chain["direct"]
    n = len(direct)
    require(n and len(d) == n+1 and len(price) == n and not chain["incoming"] and
            all(direct[1:-1]) and all(27 <= b <= LIMIT//2 for b in d)
            and all(b <= MAX_DIRECT for b in d[1:-1]), "noncanonical input")
    require(all(p is None or isinstance(p, int) and p >= 0 for p in price) and budget >= 0,
            "bad admission")
    require(all(0 <= a <= b <= n+1 and w > 0 for a, b, w in requests), "bad window")
    body = [0] + [REFERENCE.size + d[i] + (0 if ok else d[i-1]+d[i])
                  for i, ok in enumerate(direct, 1)] + [0]
    prefix = list(accumulate(body, initial=0))
    head = [0, *d[:-1], 0]
    forced = d[1] if n == 2 and not direct[0] and sum(d) > LIMIT else 0
    charges = [None, *price, None]
    # Drop the free proofs. A budget of k can skip at most k other
    # nodes between successive surviving ranks.
    nodes = [i for i, p in enumerate(charges) if p != 0]
    width = len(nodes)
    count = windows(nodes, requests, budget)
    for i in range(-1, width):
        spend = 0
        for j in range(i+1, width+1):
            if j == width:
                yield i, j, spend, 0
                break
            v = nodes[j]
            amount = count[j][0]*(body[v]+head[v])
            if i >= 0:
                u = nodes[i]
                bridge = prefix[v]-prefix[u+1]-head[v]
                if u == 0:
                    bridge += head[1]
                if u <= 1 < v:
                    bridge += forced
                amount += count[i][j-i]*bridge
            yield i, j, spend, amount
            p = charges[v]
            if p is None or spend+p > budget:
                break
            spend += p


def curve(chain, price, requests, budget):
    """Exact minimum requested bytes for all budgets from zero to the cap."""
    width = 2+sum(p != 0 for p in price)
    distance = {i: {} for i in range(-1, width+1)}
    distance[-1][0] = 0
    for i, j, charge, amount in graph(chain, price, requests, budget):
        target = distance[j]
        for spent, total in distance[i].items():
            if spent + charge <= budget:
                after = spent + charge
                target[after] = min(total+amount, target.get(after, float("inf")))
    final = distance[width]
    require(0 in final, "missing baseline")
    return list(accumulate((final.get(k, final[0]) for k in range(budget+1)), min))


def evaluate(chain, pinned, requests):
    """Direct interval replay with a separate exact partition search."""
    n = len(chain["direct"])
    result = 0
    for a, b, weight in requests:
        while a <= b and a in pinned:
            a += 1
        while a <= b and b in pinned:
            b -= 1
        a, b = max(1, a), min(n, b)
        if a <= b:
            chunk = subchain(chain, a-1, b)
            result += weight*(cost(chunk)[1]+REFERENCE.size*(b-a+1))
    return result


def exhaustive():
    """Compare all small placements to direct enumeration including blocked ends."""
    counts = Counter()
    for n in range(1, 5):
        requests = [(a, b, 1+(a+2*b)%3) for a in range(n+2) for b in range(a, n+2)]
        for left, right in ((27, 27), (6171, 6171), (6171, 96)):
            for ends in product((False, True), repeat=min(n, 2)):
                direct = ends[:1]+(True,)*(n-2)+ends[1:]
                chain = dict(lengths=[left]+[2075]*(n-1)+[right], direct=direct, incoming=False)
                for demand in (requests, [(1, n, 3), (1, 1, 2)]):
                    costs = {}
                    for bits in product((0, 1), repeat=n):
                        pins = frozenset(i for i, flag in enumerate(bits, 1) if flag)
                        costs[pins] = evaluate(chain, pins, demand)
                    for price in product((None, 0, 1), repeat=n):
                        pins = {i for i, p in enumerate(price, 1) if p == 0}
                        miss = {i for i, p in enumerate(price, 1) if p is None}
                        expected = [min(v for selected, v in costs.items() if
                                        pins <= selected and not miss & selected and
                                        len(selected)-len(pins) <= k) for k in range(n+1)]
                        require(curve(chain, price, demand, n) == expected, "incorrect cache oracle")
                        counts.update(instances=1, budgets=n+1)
    return counts


def development(receipt, stats):
    """Post hoc capacity curve for one full SP² scan after warm-up.

    Each complete development reference is either dense or fits the
    fixed patch format. This compares ideal equal-slot admission with
    rank order, abstracting away collisions. The capsule records one
    chain per key. An adjacent complete inline rank is a fixed guard.
    """
    geometry = stats["geometry"]
    require(geometry["tight"]+geometry["patch"] == geometry["complete"] and
            geometry["full_keys"] == len(receipt["chains"]), "unsupported development fixture")
    budget = geometry["patch"]
    optimum = [0]*(budget+1)
    first = [0]*(budget+1)
    used = 0
    for relation, span in zip(receipt["chains"], receipt["spans"], strict=True):
        free = {i for i, marker in enumerate(span["tight"], 1) if marker}
        n = len(relation["direct"])
        price = [0 if i in free else 1 for i in range(1, n+1)]
        order = [i for i in range(1, n+1) if i not in free]
        request = [(0 if span["left"] else 1, n+int(span["right"]), 1)]
        local = curve(relation, price, request, len(order))
        linear = [evaluate(relation, free.union(order[:k]), request) for k in range(len(order)+1)]
        # Independent chains share one total slot budget.
        optimum = [min(optimum[k-j]+local[j] for j in range(min(k, len(order))+1))
                   for k in range(budget+1)]
        first = [v+linear[max(0, min(len(order), k-used))] for k, v in enumerate(first)]
        used += len(order)
    require(used == budget and all(a <= b for a, b in zip(optimum, first, strict=True)),
            "rank-order control below optimum")
    for mode in ("stream", "count"):
        for arm, expected in (("AS-rank", optimum[0]), ("AS-patch", optimum[-1])):
            measured = stats["totals"][f"{mode}/{arm}/1"]
            require(expected == measured["access.donor_bytes"] + REFERENCE.size*measured["access.references"],
                    "bound and measured shared payload disagree")
    return dict(optimum=optimum, rank_order=first, saturation=optimum.index(optimum[-1]))


if __name__ == "__main__":
    print(dict(exhaustive()))
