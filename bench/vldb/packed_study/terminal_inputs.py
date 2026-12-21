"""Prospective synthetic transfer cases for terminal submission, with fixed seeds."""
from random import Random

from output_schedule import ENTRY, Trace

PANELS = {
    "small-chains": (41, 40, 2, 7, 4001, (37, 128, 502, 885)),
    "slot-waves": (13, 142, 2, 8, 4021, (28, 48, 102, 384)),
    "long-mixed": (2, 5, 480, 800, 4051, (50, 65, 150, 512, 3072)),
    "rare-large": (7, 39, 12, 48, 4091, (27, 81, 90, 115, 301, 6171)),
}


def trace(name):
    """Each wave opens all chains, then picks a live chain uniformly until drained."""
    groups, width, low, high, seed, palette = PANELS[name]
    rng = Random(seed)
    arrivals = []
    tick = 0
    for _ in range(groups):
        waiting = []
        for _ in range(width):
            n = rng.randint(low, high)
            start = len(arrivals)
            arrivals.append(tick)
            arrivals.extend([None]*(n-1))
            waiting.append((start+1, start+n))
            tick += 1
        while waiting:
            chosen = rng.randrange(len(waiting))
            index, limit = waiting[chosen]
            arrivals[index] = tick
            tick += 1
            if index+1 == limit:
                waiting.pop(chosen)
            else:
                waiting[chosen] = index+1, limit
    return Trace(tuple(arrivals), tuple(ENTRY+rng.choice(palette) for _ in arrivals))
