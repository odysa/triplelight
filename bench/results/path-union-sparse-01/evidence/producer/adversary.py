"""Depth, active occupancy and bucket stress without a transitive-pair oracle."""

from collections import Counter
from io import BytesIO
from typing import NamedTuple

from suite import iri, links, positive, require


class Shape(NamedTuple):
    core: int
    wide: int
    deep: int
    width: int


FULL = Shape(65_536, 179_616, 40_960, 64)
MINI = Shape(16, 39, 8, 4)
LABELS = {
    "cap65535": ("core", "bridge", "stop"),
    "cap65536": ("core", "bridge", "join"),
    "wide64": ("core", "wide", "short"),
    "wide40960": ("core", "wide", "long"),
    "star64": ("out", "back"),
}


def vertex(i):
    return iri(f"x{i:06d}")


def size(shape=FULL):
    a, n, d, b = shape
    require(2 <= b < d < a < n < 10**6 and a % b == d % b == 0, "stripe configuration")
    # One outgoing edge per rank including the isolated loop. Add
    # strip starts, bridges, the two final edges, paired depth links and the star.
    starts = a // b + (n - a + b - 1) // b
    return n + starts + (a // b - 1) + 2 + 2 * (d // b - 1) + 2 * (b - 1)


def cases(shape=FULL):
    a, n, d, b = shape
    depths = (a - 1, a, b, d, 2)
    counts = (a, a, n, n, b)
    panel = {}
    for (name, labels), depth, count in zip(LABELS.items(), depths, counts, strict=True):
        star = name == "star64"
        expected = [vertex(i) for i in range(b)] if star else [vertex(a - 1)]
        panel[name] = dict(query="SELECT ?x WHERE { ?x " + links(labels) + " ?x . } ORDER BY ?x",
                           expected=expected, order=True, policy="on" if star else "pressure",
                           group=None, depth=depth,
                           stats=dict(arms=len(labels), candidates=count, rows=len(expected)))
    return panel


def lines(shape):
    a, n, d, b = shape
    sink, extra = iri("zsink"), iri("zextra")
    for i in range(n):
        rank = vertex(i)
        if i == a - 1:
            arcs = [("core", rank)]
        else:
            last = i in (a - 2, n - 1) or (i + 1) % b == 0
            arcs = [("core" if i < a else "wide", sink if last else vertex(i + 1))]
        if i == a - 2:
            arcs.extend((("stop", extra), ("join", vertex(i + 1))))
        if (i + 1) % b == 0 and i + 1 < a - 1:
            arcs.append(("bridge", vertex(i + 1)))
            if i + 1 < d:
                arcs.extend((("short", extra), ("long", vertex(i + 1))))
        if i == 0:
            arcs.extend(("out", vertex(j)) for j in range(1, b))
        elif i < b:
            arcs.append(("back", vertex(0)))
        for label, endpoint in sorted(arcs):
            yield f"{rank} {iri(label)} {endpoint} .\n".encode()
    for label, starts in (("core", range(0, a - 1, b)), ("wide", range(a, n, b))):
        for i in starts:
            yield f"{iri('ysource')} {iri(label)} {vertex(i)} .\n".encode()


def prepare(shape=FULL):
    require(size(shape) > 0, "empty shape")
    out = BytesIO()
    out.writelines(lines(shape))
    return out.getvalue(), cases(shape)


def verify(data, shape=FULL):
    """Check every serialization, chain length, selected size and only possible return."""
    a, n, _, b = shape
    panel = cases(shape)
    order = list(LABELS)[:4]
    membership = {k: bytearray(n) for k in order}
    selectors = {iri(p).encode(): [k for k in order if p in LABELS[k]]
                 for labels in LABELS.values() for p in labels}
    lens = {k: 1 for k in order}
    prior = {k: -2 for k in order}
    maximum = dict(lens)
    selected, loops = Counter(), Counter()
    star = set()
    previous = b""
    prefix = vertex(0).encode()[:-7]
    source = iri("ysource").encode()
    sinks = {iri(k).encode() for k in ("zsink", "zextra")}

    def rank(term):
        require(term.startswith(prefix) and term.endswith(b">") and len(term) == len(prefix) + 7,
                "vertex syntax")
        x = int(term[-7:-1])
        require(0 <= x < n and term == vertex(x).encode(), "vertex range")
        return x

    for line in BytesIO(data):
        require(line > previous, "ordering or duplicate")
        previous = line
        u, p, v, dot = line.split()
        require(p in selectors and dot == b".", "N-Triples fixture")
        x = None if u == source else rank(u)
        y = None if v in sinks else rank(v)
        if not selectors[p]:
            require(p == iri("out" if x == 0 else "back").encode(), "star direction")
            star.add((x, y))
        for key in selectors[p]:
            selected[key] += 1
            if x is not None:
                membership[key][x] |= 1
            if y is not None:
                membership[key][y] |= 2
            if x is None or y is None:
                continue
            if x == y:
                require(x == a - 1, "unexpected cycle")
                loops[key] += 1
                continue
            require(x + 1 == y and prior[key] < x, "nonmonotone or repeated step")
            lens[key] = lens[key] + 1 if prior[key] + 1 == x else 2
            prior[key] = x
            maximum[key] = max(lens[key], maximum[key])
    require(data.count(b"\n") == size(shape), "triple count")
    expected = {(0, i) for i in range(1, b)} | {(i, 0) for i in range(1, b)}
    require(star == expected and positive(star) == set(range(b)), "star membership")
    for key in order:
        require(membership[key].count(3) == panel[key]["stats"]["candidates"], "candidate count")
        require(loops[key] == 1 and maximum[key] == panel[key]["depth"], "chain certificate")
    require(selected[order[0]] == selected[order[1]] and selected[order[2]] == selected[order[3]],
            "unpaired triple counts")
    return dict(triples=size(shape), selected=dict(selected), depth=maximum)
