"""Generated reachability batches. IDs are local to a single synthetic graph."""
from dataclasses import dataclass

EDGE = "urn:crj:edge"
ABSENT = "urn:crj:absent"
SIZES = {"tiny": (4,), "train": (8, 32, 128), "held": (16, 64, 256), "rectangle": (4, 16),
         "postings": (8, 32, 128), "tails": (8, 32, 128), "tradeoff": (16, 64, 256),
         "residuals": (8, 32, 128), "assistance": (8, 64, 512), "spokes": (8, 32, 128), "fans": (128, 4096),
         "dependencies": (4, 16, 64), "cycles": (4, 12, 32), "frames": (512, 4096, 16384), "frontiers": (512, 4096, 16384)}


def node(i):
    return f"urn:crj:n{i:08}"


@dataclass
class Batch:
    family: str
    n: int
    pairs: list
    plus: bool = True
    inverse: bool = False
    known: bool = True
    control: str = ""

    @property
    def variables(self):
        if self.control == "anchor":
            return ["t", "tag"]
        if self.control == "same":
            return ["s", "tag"]
        return ["s", "t", "tag"]

    def binding(self, i, s, t):
        # Interleave equal keys with distinct witnesses and exact duplicate rows.
        row = dict(s=node(s), t=node(t), tag=f"urn:crj:tag{i % 8}")
        return {k: row[k] for k in self.variables}

    def query(self):
        cols = " ".join("?" + key for key in self.variables)
        values = []
        for i, (s, t) in enumerate(self.pairs):
            row = self.binding(i, s, t)
            values.append("(" + " ".join(f"<{iri}>" for iri in row.values()) + ")")
        pred = f"<{EDGE if self.known else ABSENT}>"
        path = (f"(^{pred})" if self.inverse else pred) + ("+" if self.plus else "*")
        s = f"<{node(self.pairs[0][0])}>" if self.control == "anchor" else "?s"
        t = "?s" if self.control == "same" else "?t"
        order = f" ORDER BY {cols}" if self.control == "order" else ""
        return f"SELECT {cols} WHERE {{ VALUES ({cols}) {{ {' '.join(values)} }} {s} {path} {t} }}{order}".encode()


class Graph:
    def __init__(self):
        self.next_id = 1
        self.edges = set()

    def fresh(self, n):
        first = self.next_id
        self.next_id += n
        return list(range(first, self.next_id))

    def path(self, vertices):
        self.edges.update(zip(vertices, vertices[1:]))


def cross(a, b):
    return [(a[0], t) for t in b] + [(s, b[0]) for s in a[1:]]


def families(g, n):
    # All endpoints are graph nodes. There is no outgoing edge on any
    # demanded source and no incoming edge on the common target.
    sources = g.fresh(n)
    target, = g.fresh(1)
    g.edges.update((target, s) for s in sources)
    yield Batch("empty-column", n, [(s, target) for s in sources])
    yield Batch("empty-row", n, [(target, s) for s in sources], inverse=True)

    a, b = g.fresh(n), g.fresh(n)
    g.edges.update(zip(b, a))
    yield Batch("cross", n, cross(a, b))

    # Each high-degree center exhausts after scanning a star. Degree-one
    # roots on the other side lead to long chains. The two halves never meet.
    a, b = g.fresh(n), g.fresh(n)
    g.edges.update((a[0], leaf) for leaf in g.fresh(n))
    g.edges.update((leaf, b[0]) for leaf in g.fresh(n))
    left, right = g.fresh(n), g.fresh(n)
    g.path(left)
    g.path(right)
    g.edges.update((s, left[0]) for s in a[1:])
    g.edges.update((right[-1], t) for t in b[1:])
    demand = cross(a, b)
    yield Batch("mixed", n, demand)
    yield Batch("mixed-late-center", n, demand[1:] + demand[:1])

    # Dense cycles with no self-loop. A nonempty return needs two edges.
    clique = g.fresh(n)
    isolated, = g.fresh(1)
    g.edges.add((isolated, isolated))
    g.edges.update((s, t) for s in clique for t in clique if s != t)
    yield Batch("dense", n, [(s, t) for s in clique for t in (s, isolated)])
    yield Batch("one-slot", n, [(s, s) for s in clique], control="same")

    a, b, c, d = (g.fresh(n) for _ in range(4))
    g.edges.update(zip(a, b))
    g.edges.update(zip(c, d))
    yield Batch("disjoint", n, list(zip(a, d)))
    yield Batch("direct", n, list(zip(a, b)))
    repeated = [(a[0], b[0]), (a[1], d[0]), (a[0], b[1]), (a[1], b[1])] * (2 * n)
    yield Batch("duplicates", n, repeated)
    yield Batch("sorted", n, repeated, control="order")

    line = g.fresh(2 * n + 1)
    g.path(line)
    lengths = [1 << k for k in range((2 * n).bit_length())]
    yield Batch("geometric", n, [(line[0], line[k]) for k in lengths] +
                [(line[-k-1], line[-1]) for k in reversed(lengths)])
    yield Batch("long-inverse", n, [(line[-i-1], line[i]) for i in range(n)], inverse=True)

    hub, = g.fresh(1)
    leaves = g.fresh(n)
    g.edges.update((hub, t) for t in leaves)
    hub_pairs = [(hub, t) for t in reversed(leaves)] + [(hub, isolated)]
    yield Batch("hub", n, hub_pairs)
    yield Batch("anchor", n, hub_pairs, control="anchor")
    # The last ID is absent from every edge, even on larger combined graphs.
    absent, = g.fresh(1)
    equality = [(x, x) for x in (hub, isolated, clique[0], absent)] + [(hub, leaves[0]), (absent, hub)]
    yield Batch("nonempty-return", n, equality)
    yield Batch("identity", n, equality, plus=False)
    yield Batch("absent-link", n, equality, plus=False, known=False)
