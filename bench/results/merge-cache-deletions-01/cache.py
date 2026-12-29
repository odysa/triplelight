"""Serial cache models. Identifiers are nonnegative integers. No I/O.

The Python lru_cache decorator only shares pure transition computations
between test cases. Each simulated state is explicit and immutable.
"""
from functools import lru_cache


@lru_cache(maxsize=8192)
def clock(k, queue, block):
    """The hand is at the front. Hits and insertions set the reference bit."""
    for i, (key, mark) in enumerate(queue):
        if key == block:
            updated = queue if mark else queue[:i] + ((block, 1),) + queue[i+1:]
            return updated, False
    if len(queue) == k:
        while queue[0][1]:
            queue = queue[1:] + ((queue[0][0], 0),)
        queue = queue[1:]
    return queue + ((block, 1),), True


def lru(k, queue, block):
    """Oldest first. Fixed capacity measured in blocks."""
    if block in queue:
        i = queue.index(block)
        return queue[:i] + queue[i+1:] + (block,), False
    return (queue + (block,))[-k:], True


def fifo(k, queue, block):
    if block in queue:
        return queue, False
    return (queue + (block,))[-k:], True


def scan(k, state, sequence, access=clock):
    assert k > 0
    misses = []
    for block in sequence:
        state, missed = access(k, state, block)
        if missed:
            misses.append(block)
    return state, tuple(misses)


def eviction_order(k, queue):
    """Victim sequence if every next access is a miss. Vacancies come first."""
    return tuple(range(len(queue) - k, 0)) + tuple(
        x for bit in (0, 1) for x, mark in queue if mark == bit
    )


def vulnerable(k, queue, target):
    """Exactly the target IDs that can miss on some future restricted to target."""
    assert len(target) <= k
    order = eviction_order(k, queue)
    missing = target.difference(order)
    if not missing:
        return ()
    # Return an attaining order of distinct misses.
    count = len(missing)
    prefix = []
    for x in order:
        if x in target:
            prefix.append(x)
        else:
            count -= 1
            if count == 0:
                return tuple(sorted(missing)) + tuple(prefix)
    raise AssertionError("insufficient nontargets")


def hierarchy(k, scans, memoize=True, width=8, access=clock):
    """One thread, one index and epoch, cached block calls, sixteen shards."""
    assert k > 0 and width > 0
    memo = []
    queues = [()] * 16
    output = []
    for sequence in scans:
        visits, misses = [], []
        for block in sequence:
            if memoize and block in memo:
                i = memo.index(block)
                memo[0], memo[i] = memo[i], memo[0]
                continue
            visits.append(block)
            shard = block % 16
            queues[shard], lost = access(k, queues[shard], block)
            if lost:
                misses.append(block)
            if memoize:
                memo.insert(0, block)
                del memo[width:]
        output.append((tuple(visits), tuple(misses)))
    return output
