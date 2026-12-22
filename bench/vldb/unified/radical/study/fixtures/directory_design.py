"""Predefined profile and subsequent unseen role requests over synthetic graphs."""

from random import Random
from struct import pack

from place_design import rows_of, rotate


GRAPHS = ("empty", "one", "checker", "same", "range", "range-shift", "lanes",
          "lanes-cross", "sparse", "random", "random-empty", "single-cycle")
RATE = 1
SEED = 0xDA7253F777


def example(name):
    n = {"empty": 0, "one": 1, "same": 257, "checker": 256, "random": 769,
         "random-empty": 769, "single-cycle": 1025}.get(name, 1024)
    p = list(range(n))
    rng = Random(SEED+n)
    if name.startswith("lanes"):
        p = [(x+64) % n for x in p]
    elif name.startswith("random"):
        rng.shuffle(p)
    elif name == "single-cycle":
        order = p.copy()
        rng.shuffle(order)
        rotate(p, order)
    else:
        for start in range(0, n, 16):
            rotate(p, p[start:start+16])
    prior, future = [[0, 0] for _ in p], [[0, 0] for _ in p]
    for x in range(n):
        if name == "sparse" and x % 16 >= 3:
            continue
        if name.startswith("lanes"):
            inverse = x % 64 < 32
            held = x//64 % 2
        elif name in ("checker", "single-cycle"):
            inverse = x//16 % 2 == 0
            held = x % 2
        else:
            inverse = x < n//2
            held = x % 2
        weight = 4 if name == "same" else 64
        if not held and name != "random-empty":
            prior[p[x] if inverse else x][int(inverse)] += weight
        if name == "same":
            continue
        if held:
            if name in ("range-shift", "lanes-cross"):
                inverse = not inverse
            future[p[x] if inverse else x][int(inverse)] += weight
    if name == "same":
        future = prior
    else:
        assert all(not(a and b) for t, u in zip(prior, future) for a, b in zip(t, u))
    return rows_of(p), p, prior, future


def sequence(p, prior, future):
    profile = b"".join(pack("<III", slot, a, b) for slot, (a, b) in enumerate(prior) if a or b)
    pairs = [(slot, target, 0) for slot, target in enumerate(p) for _ in range(future[slot][0])]
    pairs += [(target, slot, 1) for slot, target in enumerate(p) for _ in range(future[target][1])]
    Random(SEED+len(pairs)).shuffle(pairs)
    return profile, b"".join(pack("<IIB", *r) for r in pairs)
