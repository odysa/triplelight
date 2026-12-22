"""Frozen finite sequences. The two prior synthetic panels stay closed."""

from random import Random

import place_design as old

CASES = ("empty", "idle", "singleton", "isolated", "interleaved", "reverse-order",
         "packed-breaks", "all-forward", "all-reverse", "staggered", "dyad",
         "shared-3", "shared-4", "shared-5", "terminal", "terminal-order",
         "hash-clash", "flat", "wide-gap", "wide-repeat")
SEED = 0xFA7352622C81B5
SIZES = (73, 127, 223, 317, 499, 769, 1043, 1831, 2719, 4057, 6263, 8111)
UNSEEN = tuple("sequence-" + str(n) for n in SIZES)


def deliberate(name):
    if name in old.CASES:
        return old.deliberate(name)
    if name == "dyad":
        p = [1, 0]
        return old.rows_of(p), old.profile(p, [(0, True)]), 1
    if name.startswith("shared-"):
        p = list(range(256))
        for start, length in ((0, 16), (16, 16), (64, 17)):
            old.rotate(p, list(range(start, start + length)))
        return old.rows_of(p), old.profile(p, [(2, True), (22, True)]), int(name[-1])
    if name.startswith("terminal"):
        p = list(range(81))
        old.rotate(p, p.copy())
        # Same mark's incoming and outgoing roles are deliberately opposed.
        pairs = [(j, True) for j in (15, 47, 79)] + [(j, False) for j in (16, 48, 80)]
        if name.endswith("order"):
            pairs.reverse()
        return old.rows_of(p), old.profile(p, pairs), 33
    if name in ("hash-clash", "flat"):
        p = list(range(8192))
        old.rotate(p, p.copy())
        slots = [i for i in p if ((i*0x9e3779b97f4a7c15) >> 58) % 64 == 63]
        if name == "flat":
            slots = list(range(0, len(p), 251))
        pairs = [((x-1) % len(p), True) for x in slots[:32]]
        return old.rows_of(p), old.profile(p, pairs), 4
    if name in ("wide-gap", "wide-repeat"):
        p = list(range(65537))
        old.rotate(p, p.copy())
        pairs = [(1, True), (17, False), (65535, True)]
        return old.rows_of(p), old.profile(p, pairs), 1 if name == "wide-gap" else 1000
    raise ValueError("unregistered graph")


def unseen(name):
    i = UNSEEN.index(name)
    n = SIZES[i]
    rng = Random(SEED + n)
    if i % 3 != 1:
        p = list(range(n))
        rng.shuffle(p)
        rows = old.rows_of(p)
    else:
        triples = set()
        while len(triples) < n:
            triples.add((2**64-1-rng.randrange(n//4), rng.randrange(4), rng.randrange(n//5)))
        rows = sorted(triples)
        p = sorted(range(n), key=lambda t: (rows[t][1], rows[t][2], rows[t][0]))
    q = (17, 67, 257)[i % 3]
    if i % 3 == 0:
        pairs = [(rng.randrange(n), rng.randrange(2) == 0) for _ in range(q)]
    elif i % 3 == 1:
        pairs = [(rng.randrange(n), True) for _ in range(q)]
    else:
        pairs = [(rng.randrange(1+n//16), rng.randrange(6) > 0) for _ in range(q)]
    return rows, old.profile(p, pairs), (1, 4, 16, 64)[i % 4]


def sample(name):
    return unseen(name) if name in UNSEEN else deliberate(name)
