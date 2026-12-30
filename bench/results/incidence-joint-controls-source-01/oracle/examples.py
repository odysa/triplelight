"""Deterministic, entirely synthetic RDF set. No source dictionary or graph."""
from common import require


def iri(name):
    return "urn:j:"+name


def indistinguishable(swapped):
    # Degree switch with zero differences in all moments up to subject exponent two.
    # One side sends 4,4,4,6 to e=2 and the other sends 3,5,5,5.
    edges = set()
    for i, (a, b) in enumerate(zip((4, 4, 4, 6), (3, 5, 5, 5), strict=True)):
        x, y, u, v = (f"{n}{i}" for n in ("x", "y", "u", "v"))
        for s, d in ((x, a), (y, b)):
            edges.update((s, f"{s}f{j}") for j in range(d - 1))
        edges.update(((x, v if swapped else u), (y, u if swapped else v), (f"z{i}", u)))
    # Common degree-7 sentinel fixes maxprod. Every degree has e=1 fillers.
    edges.update(("sentinel", f"o{i}") for i in range(7))
    edges.add(("extra", "o0"))
    require(len(edges) == 48, "switch size")
    return edges


def frames():
    families = {
        "skew": {("a","a"), ("a","b"), ("a","c"), ("b","a"), ("b","d"), ("c","a"), ("d","e")},
        "hub": {("s0", f"o{i}") for i in range(16)} | {(f"s{i}", "o0") for i in range(16)},
        "near": {("s0", f"o{i}") for i in range(15)} | {(f"s{i}", "o0") for i in range(16)},
        "paired": {("a","i"), ("a","j"), ("b","i"), ("c","k")},
        "split": {("a","j"), ("a","k"), ("b","i"), ("c","i")},
        "switch_a": indistinguishable(False),
        "switch_b": indistinguishable(True),
        "seed": {("a","a")},
        "loop": {("a","a")},
        "disjoint": {("b","c")},
        "cycle": {(f"s{i}", f"t{(i+j)%4}") for i in range(4) for j in (0,1)},
        "squares": {(f"s{i}", f"t{2*(i//2)+j}") for i in range(4) for j in (0,1)},
        "missing": set(),
    }
    return {k: frozenset(v) for k, v in families.items()}


def graph():
    rows = [f"<{iri(s)}> <{iri(p)}> <{iri(o)}> .\n" for p, edges in frames().items()
            for s, o in sorted(edges)]
    # A second serialization of one edge contributes no additional RDF triple.
    return ("".join(rows) + rows[0]).encode()
