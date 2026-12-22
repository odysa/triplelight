"""Check exact combination of chain choices by charged size and slot residue."""

from itertools import product
from random import Random

from lane_partitions import dynamic


def mark_count(length):
    return (length+15)//16 if length > 16 else 0


def charge(r, anchors, marked):
    return 8*r + (20 if marked else 8)*((r+63)//64) + 4*anchors


def ordinary(chains):
    marked = any(length > 16 for length, _ in chains)
    best = {}
    for choices in product(*(list(costs) for _, costs in chains)):
        slots = sum(k*length for k, (length, _) in zip(choices, chains))
        links = sum(k*mark_count(length) for k, (length, _) in zip(choices, chains))
        score = sum(costs[k] for k, (_, costs) in zip(choices, chains))
        bill = charge(slots, links, marked)
        best[bill] = min(best.get(bill, score), score)
    return best


def compressed(chains):
    marked = any(length > 16 for length, _ in chains)
    states = {(0, 0): 0}
    for length, costs in chains:
        next_states = {}
        for (paid, residue), (k, extra) in product(states, costs.items()):
            due = charge(residue+k*length, k*mark_count(length), marked)
            new_size = paid+due-charge(residue, 0, marked)
            key = new_size, (residue+k*length) % 64
            price = states[paid, residue]+extra
            next_states[key] = min(price, next_states.get(key, price))
        states = next_states
    best = {}
    for (size, _), score in states.items():
        best[size] = min(score, best.get(size, score))
    return best


def check():
    rng = Random(0x5A0E0D)
    entries = 0
    for trial in range(700):
        chains = []
        for _ in range(1 + trial % 5):
            length = rng.randrange(1, 18 if trial % 3 == 0 else 173)
            gaps = max(1, mark_count(length))
            costs = dynamic([[(rng.randrange(8), rng.randrange(8)) for _ in range(gaps)]
                             for _ in range(rng.randrange(1, 6))])
            chains.append((length, costs))
        exact = ordinary(chains)
        assert exact == compressed(chains)
        entries += len(exact)
    print("chain_systems", 700, "sizes", entries)


if __name__ == "__main__":
    check()
