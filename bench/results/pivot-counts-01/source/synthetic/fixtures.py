"""Finite set graphs. Only the generator, tests and offline referee import this module."""
from dataclasses import dataclass
from itertools import product


def token(value):
    return value if value.startswith('"') else f"<{value}>"


@dataclass(frozen=True, slots=True)
class Graph:
    raw: tuple
    names: tuple
    settings: tuple
    brute: bool = False

    @property
    def rows(self):
        return set(self.raw)

    def nt(self):
        return "".join(f"{token(s)} {token(p)} {token(o)} .\n" for s, p, o in self.raw).encode()

    @property
    def pairs(self):
        arms = list(product(("in", "out"), self.names))
        pairs = list(product(arms, repeat=2))
        return pairs + [pairs[1], pairs[-1], pairs[1]]

    def tsv(self):
        return "".join("\t".join(left + right) + "\n" for left, right in self.pairs).encode()


def corners(unique):
    # IRI collation including the closing angle differs from raw IRI collation.
    a, b, c, d, e = ("urn:pred:1", "urn:pred:11", "urn:pred:1!", "urn:pred:x", "urn:pred:X")
    x, y, z = ("urn:end:A", "urn:end:B", "urn:end:C")
    raw = [
        (a, a, a), (a, a, x), (x, b, b), (b, b, a), (c, a, c),
        (x, a, x), (x, a, y), (x, a, z), (y, a, x),
        (x, b, z), (y, b, z), (x, b, y),
        (x, c, z), (c, c, c), (c, c, b),
        (x, d, '"urn:end:C"'), (x, d, '"same"@en'), (x, d, '"same"@fr'),
        (x, e, '"same"@en'), (y, e, '"same"@en'), (b, e, '"urn:unknown"'),
    ]
    if unique:
        raw = sorted(set(raw), reverse=True)
    else:
        raw.extend([raw[0], raw[2], raw[5], raw[-1], raw[5], raw[5]])
    return Graph(tuple(raw), (a, b, c, d, e, x, z, "urn:unknown"),
                 ((0, 0), (1, 6), (2, 1), (3, 3), (5, 0), (5, 6), (64, 4)), True)


def hidden(opposite, tied=False, reveal=False):
    # Four constant high-frequency features fix all six mask positions.
    # The two remaining supports either coincide or are disjoint.
    decoys = ["urn:a", "urn:b", "urn:c", "urn:d"]
    p, q = "urn:rare:p", "urn:rare:q"
    if reveal:
        decoys[0], p = p, decoys[0]
    common_degree, rare_degree = (1, 2) if tied else (4, 3)
    rows = []
    for i in range(32):
        x = f"urn:center:{i}"
        for label in decoys:
            for k in range(common_degree):
                rows.append((x, label, f"urn:leaf:{k}"))
        if i < 16:
            rows.extend((x, p, f"urn:leaf:{k}") for k in range(rare_degree))
        if (i < 16) != opposite:
            rows.extend((x, q, f"urn:leaf:{k}") for k in range(rare_degree))
    settings = ((6, 0), (6, 1), (6, 6)) if tied else ((2, 2), (6, 0), (6, 6))
    return Graph(tuple(rows), (*decoys, p, q), settings, True)


def linked(swapped):
    # Q1-shaped producer and reviewer country correlation. Only reviewFor changes.
    t, f, p, c, r = ("urn:type", "urn:reviewFor", "urn:producer", "urn:country", "urn:reviewer")
    rows = [("urn:kind", t, "urn:ProductType")]
    for i in range(32):
        country = "urn:wanted" if i % 2 == 0 else "urn:other"
        rows += [(f"urn:product:{i}", t, "urn:kind"),
                 (f"urn:product:{i}", p, f"urn:maker:{i}"),
                 (f"urn:maker:{i}", c, country),
                 (f"urn:review:{i}", f, f"urn:product:{i ^ int(swapped)}"),
                 (f"urn:review:{i}", r, f"urn:person:{i}"),
                 (f"urn:person:{i}", c, country)]
    return Graph(tuple(rows), (t, f, p, c, r), ((0, 6), (5, 6)), True)


def mask():
    labels = ("urn:a", "urn:b", "urn:c", "urn:d")
    # Enumerate all bit patterns for both-role centers, independent of mask ordering.
    rows = []
    for i in range(256):
        x = f"urn:center:{i}"
        rows.extend([(x, "urn:z", "urn:t"), ("urn:h", "urn:z", x)])
        for j, p in enumerate(labels):
            for k in range(5):
                leaf = f"urn:end:{k}"
                if i >> (2 * j) & 1:
                    rows.append((x, p, leaf))
                if i >> (2 * j + 1) & 1:
                    rows.append((leaf, p, x))
    return Graph(tuple(rows), labels + ("urn:z",), tuple((5, b) for b in range(7)))


def overflow():
    p, q = "urn:p", "urn:q"
    # Repeated arm answer is larger than u32. The run crosses many block boundaries.
    rows = [("urn:center", p, f"urn:leaf:{i}") for i in range(65537)]
    rows += [(f"urn:leaf:{i}", q, "urn:center") for i in range(257)]
    return Graph(tuple(rows), (p, q, "urn:center", "urn:none"), ((1, 6), (2, 0), (2, 6)))


def tail():
    def label(i):
        return f"urn:predicate:{i:05d}"

    # A frequent late predicate lies just outside the bounded prefix.
    rows = [("urn:hub", label(i), "urn:leaf") for i in range(16387)]
    rows += [("urn:hub", label(16386), f"urn:leaf:{i}") for i in range(257)]
    labels = tuple(label(i) for i in (0, 1, 2, 16383, 16384, 16386))
    return Graph(tuple(rows), labels + ("urn:leaf", "urn:unknown"), ((2, 6), (16384, 0)))


BUILDERS = {
    "corners": lambda: corners(False),
    "dedup": lambda: corners(True),
    "order6": lambda: corners(False),
    "overlap": lambda: hidden(False),
    "disjoint": lambda: hidden(True),
    "tie-same": lambda: hidden(False, tied=True),
    "tie-apart": lambda: hidden(True, tied=True),
    "swap-same": lambda: hidden(False, tied=True, reveal=True),
    "swap-apart": lambda: hidden(True, tied=True, reveal=True),
    "linked": lambda: linked(False),
    "swapped": lambda: linked(True),
    "bits": mask,
    "hub": overflow,
    "tail": tail,
}
