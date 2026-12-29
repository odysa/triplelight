"""Small deterministic physical graph families. No dependency on the candidate index."""

from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256
from heapq import merge


SCALES = {"toy": 8, "m1": 512, "m4": 896}
FIXED = ("empty", "open", "singleton", "dangling", "boundary")
SCALING = ("uneven", "reverse", "repeat", "scramble", "fan", "miss", "bridge",
           "switch", "weave", "stride", "sparse", "hub",
           "uniform", "parity", "uniform-live", "parity-live")
PREDICATES = (11, 13, 17)
TOP = 2**64 - 1


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def permutation(n, name):
    # SHA ranks have an explicit numeric tie break. No global stream state.
    def key(i):
        return sha256(f"rect-v1/{name}/{i}".encode("ascii")).digest(), i
    return sorted(range(n), key=key)


def shuffled(n, degree, seed, reverse):
    """A regular union of matchings, with no repeated row or column."""
    require(0 < degree < n, "bad regular degree")
    rows = permutation(n, seed + "/a")
    cols = permutation(n, seed + "/b")
    offsets = permutation(n, seed + "/d")[:degree]
    # No nonzero translation may preserve the offset set. The interval
    # fallback is proper, nonempty and has just one rising boundary.
    marked = bytearray(n)
    for t in offsets:
        marked[t] = 1
    if marked in (marked + marked)[1:-1]:
        offsets = range(degree)
    if reverse:
        rows, cols = cols, rows
        offsets = [-t for t in offsets]
    inv = [0] * n
    for i, value in enumerate(cols):
        inv[value] = i
    for r in rows:
        yield sorted(inv[(r+t) % n] for t in offsets)


def parity_rows(n, seed, mixed, reverse):
    """ID order inside each group is (input bit, output bit, local rank)."""
    m = n//4
    require(n == 4*m, "bit groups")
    left = permutation(m, seed + "/source")
    right = permutation(m, seed + "/target")
    if reverse:
        left, right = right, left
    source_shift, target_shift = (2*m, m) if reverse else (m, 2*m)
    for i in range(n):
        out_bit = (i//source_shift) & 1
        t = left[i % m]
        row = []
        for j in range(n):
            in_bit = (j//target_shift) & 1
            choice = (t & right[j % m]).bit_count() % 2 if mixed else 0
            if out_bit ^ in_bit == choice:
                row.append(j)
        yield row


@dataclass(frozen=True, slots=True)
class Link:
    role: int
    left: Sequence[int]
    right: Sequence[int]
    kind: str = "all"
    degree: int = 0
    seed: str = ""

    def size(self):
        return len(self.left) * (len(self.right) if self.kind == "all" else self.degree)

    def neighbors(self, n, reverse):
        d = self.degree
        if self.kind == "equal":
            require(d and n % d == 0, "unequal parts")
            for i in range(n):
                start = i - i % d
                yield range(start, start + d)
        elif self.kind in ("uniform", "parity"):
            require(2*d == n, "bit degree")
            yield from parity_rows(n, self.seed, self.kind == "parity", reverse)
        elif self.kind == "shuffle":
            yield from shuffled(n, d, self.seed, reverse)
        else:
            require(self.kind == "band" and 0 < d < n, "band")
            sign = -1 if (self.role == 2) ^ reverse else 1
            for i in range(n):
                yield sorted((i+sign*t) % n for t in range(d))

    def rows(self, predicates, reverse):
        left, right = self.left, self.right
        pred = predicates[self.role]
        if reverse:
            left, right = right, left
            pred = predicates[2-self.role]
        if self.kind == "all":
            for a in left:
                for b in right:
                    yield a, pred, b
        else:
            require(len(left) == len(right), "square block expected")
            for a, indices in zip(left, self.neighbors(len(left), reverse), strict=True):
                for j in indices:
                    yield a, pred, right[j]


@dataclass(frozen=True, slots=True)
class Spec:
    links: tuple
    count: int | None
    wedges: tuple | None
    predicates: tuple = PREDICATES
    reverse: bool = False

    def rows(self):
        return merge(*(link.rows(self.predicates, self.reverse) for link in self.links))

    def size(self):
        return sum(link.size() for link in self.links)


def cycle(sets, kind="all", degree=0):
    return tuple(Link(i, sets[i], sets[(i+1) % 3], kind, degree, str(i)) for i in range(3))


def roles(n):
    return tuple(range(64 + i*n, 64 + (i+1)*n) for i in range(3))


def direct(name):
    if name == "boundary":
        # IDs are global, with no disjointness assumption between any positions.
        edges = (((0, 0), (0, TOP), (TOP, 1), (TOP, TOP), (1, 0)),
                 ((0, 0), (TOP, 0), (1, TOP), (TOP, TOP), (1, 1)),
                 ((0, 0), (TOP, TOP), (0, TOP), (1, 1), (1, TOP)))
        links = tuple(Link(i, (s,), (o,)) for i, pairs in enumerate(edges) for s, o in pairs)
        return Spec(links, 6, (8, 8, 9), (TOP, 0, 1))
    if name == "dangling":
        edges = (((2, 10), (3, 10), (4, 11), (8, 13)),
                 ((10, 20), (10, 21), (12, 22), (12, 23)),
                 ((20, 2), (21, 4), (21, 2), (30, 8), (31, 3)))
        links = tuple(Link(i, (s,), (o,)) for i, pairs in enumerate(edges) for s, o in pairs)
        return Spec(links, 2, (4, 3, 5))
    if name == "empty":
        return Spec((), 0, (0, 0, 0))
    if name == "open":
        return Spec(cycle(roles(3))[:2], 0, (27, 0, 0))
    require(name == "singleton", "fixed case")
    return Spec(cycle(roles(1)), 1, (1, 1, 1))


def uneven(n, reverse):
    # Disjoint components with different directional degrees, including
    # dense, many-to-one, one-to-many and many singleton components.
    dims = [(n, n//2, n//4), (n//8, n, n), (n, 1, n//2),
            (1, 1, n), (n//2, n, n//2), (1, n, n//4)]
    singletons = n//8
    links = list(cycle(roles(singletons), "equal", 1))
    start = 64 + 3*singletons
    total = singletons
    for x, y, z in dims:
        sets = []
        for length in (x, y, z):
            sets.append(range(start, start+length))
            start += length
        links.extend(cycle(sets))
        total += x*y*z
    return Spec(tuple(links), total, (total,)*3, reverse=reverse)


def crossed(name, n):
    # Q and R stay inside each group. A twisted P crosses groups.
    def labels(i, g):
        first = 64 + 2*n*i
        if name == "weave":
            return tuple(first + 2*j + g for j in range(n))
        mul = 2**32 + 1 if name == "stride" else 1
        return tuple(mul*(first+n*g+j) for j in range(n))

    links = []
    for g in (0, 1):
        matched = g if name == "fan" else 1-g
        kind = "shuffle" if name == "switch" else "equal"
        links.append(Link(0, labels(0, g), labels(1, matched), kind, n//2, f"P{g}"))
        links.append(Link(1, labels(1, g), labels(2, g)))
        links.append(Link(2, labels(2, g), labels(0, g)))
    extra = 0
    if name not in ("fan", "miss"):
        links.extend(cycle(((2, 3), (4, 5), (6, 7))))
        extra = 8
    base = n**3
    return Spec(tuple(links), base if name == "fan" else extra,
                (base+extra, 2*base+extra, base+extra))


def matched(name, scale):
    m = {"toy": 4, "m1": 160, "m4": 288}[scale]
    n = 4*m
    live = name.endswith("-live")
    links = []

    def group(i, g):
        # Interleave groups, so both controls have identical unit-run counts.
        start = 64 + 2*n*i + g
        return range(start, start+2*n, 2)

    for i in range(3):
        for g in (0, 1):
            h = 1-g if not live and i == 0 else g
            links.append(Link(i, group(i, g), group((i+1) % 3, h),
                              name.split("-")[0], n//2, f"bit{i}g{g}"))
    if not live:
        links.extend(cycle(((2, 3), (4, 5), (6, 7))))
    return Spec(tuple(links), n**3//4 if live else 8, (n**3//2 + (0 if live else 8),)*3)


def spec(name, scale):
    require(scale in SCALES, "scale")
    if name in FIXED:
        require(scale == "toy", "this fixture has only a toy profile")
        return direct(name)
    require(name in SCALING, "case")
    n = SCALES[scale]
    if name.split("-")[0] in ("uniform", "parity"):
        return matched(name, scale)
    if name in ("uneven", "reverse"):
        return uneven(n, name == "reverse")
    if name in ("repeat", "scramble"):
        kind = "equal" if name == "repeat" else "shuffle"
        return Spec(cycle(roles(2*n), kind, n), 2*n**3 if name == "repeat" else None,
                    (2*n**3,)*3)
    if name == "hub":
        m, d = {"toy": (37, 3), "m1": (65537, 14), "m4": (131072, 30)}[scale]
        x, z = range(64, 64+m), range(64+m, 64+2*m)
        absent = range(64+2*m, 64+2*m+d)
        arms = (Link(0, x, (1,)), Link(1, (1,), z),
                Link(2, z, absent), Link(2, (z[0],), (x[0],)))
        return Spec(arms, 1, (m*m, m*d+1, 1))
    if name == "sparse":
        m, d = {"toy": (31, 4), "m1": (65536, 8), "m4": (131072, 10)}[scale]
        return Spec(cycle(roles(m), "band", d), m*d*(d+1)//2, (m*d*d,)*3)
    return crossed(name, n)
