"""Deterministic physical controls. No held web graph inputs."""

from random import Random

CASES = ("empty", "idle", "singleton", "isolated", "joint", "tie",
         "interleaved", "reverse-order", "packed-breaks", "all-forward",
         "all-reverse", "staggered")
SEED = 0xF7A20261222024
SIZES = (17, 63, 65, 257, 509, 1025, 2047, 4093)
HIDDEN = tuple("fresh-" + str(n) for n in SIZES)


def rows_of(p):
    # A distinct PO label per posting and distinct subject per local slot.
    return sorted((i, j // 11, j) for j, i in enumerate(p))


def rotate(p, nodes):
    for src, dst in zip(nodes, [*nodes[1:], nodes[0]]):
        p[src] = dst


def profile(p, pairs):
    return [(p[j], j, 1) if rev else (j, p[j], 0) for j, rev in pairs]


def deliberate(name):
    if name == "empty":
        return [], [], 1
    n = {"singleton":1, "isolated":2048, "joint":8, "tie":8,
         "packed-breaks":513}.get(name, 256)
    p = list(range(n))
    if name in ("joint", "tie", "interleaved", "reverse-order"):
        rotate(p, [0, 1, 2])
        rotate(p, [3, 4, 5])
        pairs = [(0, True)]*12 if name == "tie" else [(j, True) for _ in range(10) for j in (0, 3)]
        if n == 256:
            for start in range(64, n, 16):
                rotate(p, list(range(start, start+16)))
            pairs += [(j, j<128) for _ in range(64) for i in range(64) for j in (64+i,128+i)]
        if name == "reverse-order":
            pairs.reverse()
        return rows_of(p), profile(p,pairs), 1
    for at in range(0, n, 31):
        rotate(p,list(range(at,min(n, at+31))))
    if name == "idle":
        return rows_of(p), [], 1
    if name == "isolated":
        return rows_of(p), profile(p,[(n-1, True)]), 1
    if name == "staggered":
        pairs = [(k, (k//31)%2) for k in range(n)]
        return rows_of(p), profile(p,pairs), 16
    if name == "packed-breaks":
        pairs = [(i, i%3!=2) for i in range(n-1,-1,-1)]
        return rows_of(p), profile(p,pairs), 3
    if name not in ("all-forward","all-reverse","singleton"):
        raise ValueError("unknown graph")
    return rows_of(p),profile(p,[(i,name!="all-forward") for i in range(n)]),4


def fresh(name):
    i = HIDDEN.index(name)
    rng = Random(SEED ^ SIZES[i])
    n = SIZES[i]
    if i % 2:
        # Distinct triples with repeated subjects, labels and full-width IDs.
        triples = set()
        while len(triples) < n:
            triples.add((2**64-1-rng.randrange(1+n//5),
                         rng.randrange(3), rng.randrange(1+n//7)))
        rows = sorted(triples)
        p = sorted(range(n), key=lambda t: (rows[t][1], rows[t][2], rows[t][0]))
    else:
        p = list(range(n))
        rng.shuffle(p)
        rows = rows_of(p)
    if i % 4 == 0:
        pairs = [(rng.randrange(n),bool(rng.randrange(2))) for _ in range(2*n)]
    elif i % 4 == 1:
        pairs = [(j,True) for j in range(n) if p[j] < n//3]
    elif i % 4 == 2:
        pairs = [(j, j >= n//2) for j in range(n)]
        rng.shuffle(pairs)
    else:
        pairs = [(rng.randrange(1+n//8), rng.randrange(5)!=0) for _ in range(n)]
    return rows, profile(p,pairs), (1,3,11,23)[i%4]


def sample(name):
    return fresh(name) if name in HIDDEN else deliberate(name)
