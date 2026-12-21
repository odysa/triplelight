"""Registered unary chains. The Rust trial reads only the ranges and controls.

A region [lo,hi) generates one triple for each integer in the range, all
with that leaf's own predicate. Expected answers use set intersection.
"""
from dataclasses import dataclass
from itertools import product

ORDERS = ("off", "outer", "inner", "count")
MODES = ("ids", "owned")
KERNELS = ("memory", "legacy", "stream", "packed")
CAP = 8 << 20
N = 2048
HEADER = ("case", "intervals", "kernel", "delivery", "order", "quota", "expect")


@dataclass(frozen=True)
class Case:
    name: str
    regions: tuple[tuple[int, int], ...]

    def counts(self):
        sets = [set(range(a, b)) for a, b in self.regions]
        tail = sets[-1].copy()
        sizes = [len(tail)]
        for left in reversed(sets[:-1]):
            tail.intersection_update(left)
            sizes.append(len(tail))
        return tuple(map(len, sets)), tuple(reversed(sizes))

    def interval_text(self):
        return ",".join(f"{a}..{b}" for a, b in self.regions)


def shapes():
    full = (0, N)
    for d in (2, 4, 8, 16):
        split = ((0, N//2), (N//2, N))
        yield Case(f"split{d}", (full,)*(d-2)+split)
        yield Case(f"equal{d}", (full,)*d)
    yield Case("overlap", tuple((113*i, 113*i+1536) for i in range(8)))
    yield Case("left-heavy", ((0, 128), (0, 128), full, (8, 24)))
    yield Case("right-heavy", ((0, 128), (0, 128), (8, 24), full))
    yield Case("empty-first", ((0, 0), full, full, full))
    yield Case("empty-last", (full, full, full, (0, 0)))
    yield Case("skew", ((0, 512),)+((0, 1280),)*4)
    yield Case("interior-miss", (full,)*3+((N, 2*N),)+(full,)*4)


def controls():
    for case, kernel in product(shapes(), KERNELS):
        yield case, kernel, CAP, "ok"
    pressure = Case("pressure", ((0, N),)*7+((N, 2*N),))
    yield pressure, "small", 63 << 10, "memory_limit"
    yield pressure, "closed", 96 << 10, "memory_limit"
    yield pressure, "broken", CAP, "storage_error"
    yield pressure, "auto", 96 << 10, "ok"


def panel():
    for (case, kernel, quota, expected), mode, order in product(controls(), MODES, ORDERS):
        yield (case.name, case.interval_text(), kernel, mode, order, str(quota), expected)


def render():
    return "".join("\t".join(row)+"\n" for row in (HEADER, *panel()))


if __name__ == "__main__":
    print(render(), end="")
