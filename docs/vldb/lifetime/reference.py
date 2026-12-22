"""Independent full-grid evaluator and replay of an explicit interleaving."""

from collections import Counter
from itertools import product


def remaining(queues):
    return Counter(x for row in queues for step in row for x in step.labels)


def execute(queues, costs, path, hold=True):
    """Use the literal request stream, without projecting an axis or computing a summary."""
    counts = remaining(queues)
    offsets, private = [0]*len(queues), [0]*len(queues)
    paid = {}
    peak = 0
    for i in path:
        if not 0 <= i < len(queues) or offsets[i] >= len(queues[i]):
            raise ValueError("invalid queue selection")
        step = queues[i][offsets[i]]
        offsets[i] += 1
        private[i] = step.private
        for x in step.labels:
            counts[x] -= 1
            paid[x] = costs[x][0]
        if hold:
            peak = max(peak, sum(paid.values())+sum(private)+step.scratch)
        for x in step.labels:
            if not counts[x]:
                paid[x] = costs[x][0]-costs[x][1]
        if not hold:
            peak = max(peak, sum(paid.values())+sum(private)+step.scratch)
    if offsets != list(map(len, queues)):
        raise ValueError("incomplete interleaving")
    return peak


def full(queues, costs, hold=True):
    """Compute a minimax DP using first and final occurrence counts at every full state."""
    total = remaining(queues)
    prices = {}
    for state in product(*(range(len(row)+1) for row in queues)):
        prior = [row[:end] for row, end in zip(queues, state, strict=True)]
        charges = remaining(prior)
        paid = sum(costs[x][0]-(costs[x][1] if n == total[x] else 0) for x, n in charges.items())
        resident = paid + sum(row[-1].private for row in prior if row)
        options = []
        for i, row in enumerate(prior):
            if not row:
                continue
            request = row[-1]
            restore = sum(costs[x][1] for x in set(request.labels) if charges[x] == total[x])
            via = resident + request.scratch + (restore if hold else 0)
            before = (*state[:i], state[i]-1, *state[i+1:])
            options.append(max(prices[before], via))
        prices[state] = min(options, default=0)
    return prices[tuple(map(len, queues))]
