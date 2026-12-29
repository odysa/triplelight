"""Independent orientation and scaled wedge-capacity certificate checker."""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path


def require(value, message):
    if not value:
        raise ValueError(message)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate field")
    return obj


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def identify(rows):
    require(isinstance(rows, list), "edge array")
    last = None
    for e in rows:
        require(isinstance(e, list) and len(e) == 3 and all(type(x) is int and x >= 0 for x in e)
                and e[0] < 4 and max(e) < 2**64, "part and two u64 keys")
        require(last is None or last < e, "support must be sorted and unique")
        last = e
    return sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def check_grid(left, right, scale):
    """All row/column subset inequalities from their prefix maxima."""
    a, b = len(left), len(right)
    left.sort(reverse=True)
    right.sort(reverse=True)
    prefix, j, rhs = 0, 0, 0
    for i in range(a+1):
        if i:
            prefix += left[i-1]
        while j < b and right[j] > scale*(a-i):
            rhs += right[j]
            j += 1
        require(prefix+rhs <= scale*(i*b+(a-i)*j), "overloaded wedge grid")


def verify(rows, proof, h):
    require(type(h) is int and h >= 1, "positive inverse tolerance")
    require(type(proof) is dict and set(proof) ==
            {"support", "h", "method", "rounds", "cap", "score", "scale", "charge", "even_head"},
            "record")
    require(proof["support"] == identify(rows), "support identity")
    for k in ("h", "rounds", "cap", "score", "scale"):
        require(type(proof[k]) is int and proof[k] >= 0, k)
    require(proof["h"] == h and proof["scale"] > 0 and proof["rounds"] <= proof["cap"], "limits")
    T = proof["cap"]
    if proof["method"] == "accelerated":
        require(T*(T-1) < 8*h*(h+1) <= T*(T+1), "schedule")
    else:
        require((proof["method"], T) in (("zero", 8*h*h), ("shifted", 2*h*h),
                                         ("trim", 64*h**3)), "schedule")
    loads, bits, scale = proof["charge"], proof["even_head"], proof["scale"]
    for arr in (loads, bits):
        require(type(arr) is list and len(arr) == len(rows)
                and all(type(x) is int and x >= 0 for x in arr), "integer certificate")
    vertices = defaultdict(lambda: ([], []))
    outgoing = defaultdict(lambda: [0, 0])
    for (i, x, y), load, bit in zip(rows, loads, bits, strict=True):
        require(bit <= 1, "orientation")
        u = (i, x)
        v = ((i+1) % 4, y)
        vertices[u][1].append(load)
        vertices[v][0].append(load)
        if bit == i % 2:
            outgoing[u][1] += 1
        else:
            outgoing[v][0] += 1
    score = 0
    for u, (left,right) in vertices.items():
        a, b = outgoing[u]
        score += len(left)*len(right)-a*b
        check_grid(left, right, scale)
    require(score == proof["score"], "primal score")
    require(h*score*scale <= (h+1)*sum(loads), "ratio certificate")
    return score


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("graph", type=Path)
    parser.add_argument("proof", type=Path)
    parser.add_argument("h", type=int)
    args = parser.parse_args()
    verify(read(args.graph), read(args.proof), args.h)
    print("certified")
