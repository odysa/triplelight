"""Degree-matched directed cycles. All inputs use three disjoint vertex sets."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from struct import Struct

ROW = Struct("<QQQ")
PREDICATES = (11, 13, 17)
FAMILIES = ("uniform", "diagonal", "shift", "residue", "holes", "rows", "columns", "singletons")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def weight(family, k, axis, i, j):
    if family == "uniform":
        return 2
    if family in ("diagonal", "shift"):
        step = int(family == "shift" and axis == 2)
        return 1 + k * ((i + step) % k == j)
    if family in ("residue", "holes"):
        t = 1 if family == "residue" else 2
        return 2 + t * (((i + 1) % k == j) - (i == j))
    if family in ("rows", "columns"):
        if family == "columns":
            i, j = j, i
        return 2 if i < k - 2 else 4 * ((i ^ j) % 2 == 0)
    raise ValueError("unexpected family")


def expected(family, k):
    if family == "singletons":
        return 2 * k**2
    if family == "uniform":
        return 8 * k**3
    if family == "diagonal":
        return (k + 7) * k**3
    if family == "shift":
        return 7 * k**3
    if family in ("residue", "holes"):
        return 8 * k**3 - k * (1 if family == "residue" else 8)
    if family in ("rows", "columns"):
        return 8 * k**3 + 64
    raise ValueError("unexpected family")


def matrix(family, k, axis):
    slots = range(k)
    m = [[weight(family, k, axis, i, j) for j in slots] for i in slots]
    require(all(sum(r) == 2 * k for r in m), "wrong outgoing degree")
    require(all(sum(c) == 2 * k for c in zip(*m)), "wrong incoming degree")
    return m


def rows(family, k):
    n = 2 * k**2
    def term(a, t):
        return 1000 + a * n + t

    if family == "singletons":
        require(3 * (2 * k - 1) < n, "extra wrap")
        for a, p in enumerate(PREDICATES):
            b = (a + 1) % 3
            for i in range(n):
                for j in sorted((i + d) % n for d in range(2 * k)):
                    yield term(a, i), p, term(b, j)
        return
    x, y, z = (matrix(family, k, a) for a in range(3))
    trace = sum(w * v * z[h][i]
                for i, r in enumerate(x) for j, w in enumerate(r)
                for h, v in enumerate(y[j]))
    require(trace == expected(family, k), "cycle formula mismatch")
    for a, (p, m) in enumerate(zip(PREDICATES, [x, y, z], strict=True)):
        b = (a + 1) % 3
        u = 0
        for row in m:
            for j, cnt in enumerate(row):
                for _ in range(cnt):
                    for v in range(2 * k * j, 2 * k * (j + 1)):
                        yield term(a, u), p, term(b, v)
                    u += 1
        require(u == n, "wrong domain size")


def make(out, family, k):
    require(family in FAMILIES and 4 <= k <= 256 and k % 2 == 0, "invalid scale or family")
    out.mkdir()
    prev = None
    raw = sha256()
    m = 0
    with (out / "triples.le").open("xb", buffering=1 << 20) as fh:
        for t in rows(family, k):
            require(prev is None or prev < t, "not strict SPO")
            b = ROW.pack(*t)
            fh.write(b)
            raw.update(b)
            m += 1
            prev = t
    require(m == 12 * k**3, "wrong number of edges")
    meta = {"family": family, "k": k, "sha256": raw.hexdigest(),
            "active": 6 * k**2, "degree": 2 * k, "triples": m,
            "one_first_join": 8 * k**4, "count": expected(family, k)}
    (out / "predicates.txt").write_text("11 13 17\n", encoding="ascii")
    (out / "expected.json").write_text(json.dumps(meta, sort_keys=True) + "\n", encoding="ascii")
    return meta


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("family", choices=FAMILIES)
    cli.add_argument("k", type=int)
    cli.add_argument("out", type=Path)
    opt = cli.parse_args()
    print(json.dumps(make(opt.out, opt.family, opt.k), sort_keys=True))
