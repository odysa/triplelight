"""Deterministic arrival and width controls for pressure admission, without graph data."""
from random import Random

from output_schedule import ENTRY, Trace

REGIMES = {
    "bursts": (43, 211, 1499, 19, (27, 88, 214, 484, 511, 1496, 3570)),
    "slots": (131, 79, 2011, 1, (27, 31, 38, 123)),
    "outliers": (29, 317, 2221, 3, (32, 39, 42, 52, 64, 86, 6171)),
    "skew": (19, 461, 2531, 7, (28, 384, 512, 1024, 1536)),
}


def generate(label):
    """Open every chain before advancing a seeded random sequence of short bursts."""
    chains, length, seed, maximum, palette = REGIMES[label]
    rng = Random(seed)
    n = chains*length
    order = list(range(0, n, length))
    active = list(range(chains))
    used = [1]*chains
    while active:
        index = rng.randrange(len(active))
        if label == "skew":
            index = min(index, rng.randrange(len(active)), rng.randrange(len(active)))
        chain = active[index]
        count = min(length-used[chain], rng.randint(1, maximum))
        rank = chain*length+used[chain]
        order.extend(range(rank, rank+count))
        used[chain] += count
        if used[chain] == length:
            del active[index]
    arrival = [0]*n
    for instant, rank in enumerate(order):
        arrival[rank] = instant
    return Trace(tuple(arrival), tuple(rng.choice(palette)+ENTRY for _ in range(n)))


def encode(trace):
    """Headerless journal with one key per synthetic frame and no sharing proposals."""
    return b"".join((i | ((trace.sizes[i]-ENTRY) << 23)).to_bytes(8, "little")
                    for i in trace.order())
