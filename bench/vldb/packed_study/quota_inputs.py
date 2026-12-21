"""Two registered transfer families for simultaneous submission and view limits."""
from random import Random

from output_schedule import ENTRY, Trace

NEW = ("delayed-pairs", "alternating")


def prepared(label):
    if label == "delayed-pairs":
        n, seed = 119, 4993
    elif label == "alternating":
        n, seed = 27, 5003
    else:
        raise ValueError("unknown trace")
    rng = Random(seed)
    arrival, widths = [], []
    clock = 0
    for group in range(8):
        waiting = []
        for i in range(n):
            length = (rng.choice((2, 3, 4, 12, 25)) if n > 100 else rng.randint(24, 75))
            start = len(arrival)
            waiting.append((start+1, start+length))
            arrival.extend([clock]+[None]*(length-1))
            clock += 1
            for j in range(length):
                large = (j == length-1) if n > 100 else ((i+j+group) % 3 == 0)
                choices = (257, 504, 914, 1537, 4096) if large else (27, 32, 80, 93)
                widths.append(ENTRY+rng.choice(choices))
        while waiting:
            index = rng.randrange(len(waiting))
            rank, end = waiting[index]
            burst = min(end-rank, 1 if n > 100 else rng.randint(1, 9))
            arrival[rank:rank+burst] = list(range(clock, clock+burst))
            clock += burst
            if rank+burst == end:
                waiting.pop(index)
            else:
                waiting[index] = rank+burst, end
    return Trace(tuple(arrival), tuple(widths))
