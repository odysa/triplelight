"""Enumerate all nonempty legal two-root/two-key prefixes up to renaming."""
from collections import Counter
from itertools import product

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clock import Clock


def choices(seen, done, parked):
    roots, keys = seen
    for root in range(min(len(roots)+1, 2)):
        if root in parked:
            yield root, parked[root][0]
        else:
            for key in range(min(len(keys)+1, 2)):
                if (root, key) not in done:
                    yield root, key


def play(word, write):
    clock = Clock(2, 1 << 16)
    seen = [(set(), set()), (set(), set())]
    done = [set(), set()]
    parked = [{}, {}]
    positions = set()
    for pair in word:
        for i, (root, key) in enumerate(pair):
            seen[i][0].add(root)
            seen[i][1].add(key)
            if root not in parked[i]:
                parked[i][root] = key, clock.expose(i, key)
            assert parked[i][root][0] == key
        x, y = (parked[i][pair[i][0]][1] for i in range(2))
        dt = active = steps = 0
        while True:
            event = clock.step(x, y)
            dt += event.ticks
            active += event.activations.bit_count()
            steps += 1
            if event.deliveries:
                break
        reuse = 0
        for i, (root, key) in enumerate(pair):
            if event.deliveries & (1 << i):
                if (i, key) in positions:
                    reuse |= 1 << i
                positions.add((i, key))
                done[i].add((root, key))
                del parked[i][root]
        (f, x), (r, y) = pair
        key = f + 2*r + 4*x + 8*y
    if word:
        write(len(word), key, event.deliveries, reuse, dt, steps, active)
    return product(*(choices(seen[i], done[i], parked[i]) for i in range(2)))


def enumerate_histories(write):
    current = [()]
    sizes = Counter()
    while current:
        word = current.pop()
        if word:
            sizes[len(word)] += 1
        current.extend(word+(p,) for p in play(word, write))
    return dict(sorted(sizes.items()))


if __name__ == "__main__":
    counts = enumerate_histories(print)
    if counts != {1: 1, 2: 9, 3: 40, 4: 102, 5: 158, 6: 110}:
        raise ValueError("unexpected canonical history depths")
