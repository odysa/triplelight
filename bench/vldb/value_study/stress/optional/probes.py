"""Synthetic inputs and closed-form expected bags. No observed query results."""

from dataclasses import dataclass
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import fixture
from folds import MAX, XSD


@dataclass(frozen=True)
class Case:
    query: bytes
    variables: list
    rows: list
    kind: str
    blank: bool


def literal(value, kind="integer"):
    return {"type": "literal", "datatype": XSD + kind, "value": str(value)}


def iri(name):
    return {"type": "uri", "value": "urn:" + name}


def blank(name):
    return {"type": "bnode", "value": name}


def cases():
    result = {}

    def add(name, query, variables, rows, kind="bag", blank_key=False):
        fixture.require(name not in result, "repeated case")
        result[name] = Case((query + "\n").encode(), variables.split(), rows, kind, blank_key)

    ints = [literal(x) for x in ("+1", "-1", MAX)]
    doubles = [literal(x, "double") for x in ("-1.0E18", "1.0E18", "5.0E0")]
    for family, values, total in (("i", ints, literal(MAX)), ("d", doubles, literal(5, "double"))):
        for tail, copies, witnesses in (("copy", 1, ["a", "b"]), ("w", 2, ["w1", "w2", "w3", "w4", "w5"])):
            # Smaller degree leads the optional star. The numeric leaf changes sides.
            name = family + ("-inner" if tail == "copy" else "-outer")
            seeds = " ".join(["<urn:s>"] * copies)
            body = (f"WHERE {{ VALUES ?k {{ {seeds} }} OPTIONAL {{ "
                    f"?k <urn:{family}> ?v . ?k <urn:{tail}> ?c }} }}")
            rows = [dict(v=v, c=iri(c)) for v in values for c in witnesses] * copies
            add(name + "-bag", "SELECT ?v ?c " + body, "v c", rows)
            add(name + "-fold", "SELECT (SUM(DISTINCT ?v) AS ?s) (COUNT(?c) AS ?n) " + body,
                "s n", [dict(s=total, n=literal(len(rows)))], "encounter")
            if name == "i-inner":
                # Twice MAX cannot fit the default signed 64-bit accumulator.
                add("checked-range", "SELECT (SUM(?v) AS ?s) (COUNT(*) AS ?n) " + body,
                    "s n", [dict(n=literal(6))], "range")

    misses = ("WHERE { VALUES ?k { <urn:s> <urn:s> <urn:only-copy> <urn:only-i> } "
              "OPTIONAL { ?k <urn:i> ?v . ?k <urn:copy> ?c } }")
    rows = [dict(k=iri("s"), v=v, c=iri(c)) for v in ints for c in ("a", "b")] * 2
    rows += [dict(k=iri(k)) for k in ("only-copy", "only-i")]
    add("miss-bag", "SELECT ?k ?v ?c " + misses, "k v c", rows)
    counts = "SELECT ?k (COUNT(*) AS ?n) (COUNT(?v) AS ?nv) (COUNT(?c) AS ?nc) "
    add("miss-count", counts + misses + " GROUP BY ?k", "k n nv nc",
        [dict(k=iri(k), n=literal(n), nv=literal(m), nc=literal(m))
         for k, n, m in (("s", 12, 12), ("only-copy", 1, 0), ("only-i", 1, 0))])

    keys = ("WHERE { VALUES ?dup { 1 1 } <urn:pool> <urn:key> ?k "
            "OPTIONAL { ?k <urn:v> ?v . ?k <urn:ticket> ?c } }")
    rows = [dict(k=blank(k), v=literal(v), c=iri(c))
            for k, v, c in (("a", 1, "a"), ("a", 1, "b"), ("b", 1, "c"), ("b", 2, "c"))]
    rows += [dict(k=blank("c")), dict(k=blank("d"))]
    add("blank-bag", "SELECT ?k ?v ?c " + keys, "k v c", rows * 2, blank_key=True)
    add("blank-count", counts + "(SUM(IF(BOUND(?v), ?v, 0)) AS ?s) " + keys + " GROUP BY ?k",
        "k n nv nc s", [dict(k=blank(k), n=literal(n), nv=literal(m), nc=literal(m), s=literal(s))
                        for k, n, m, s in (("a", 4, 4, 4), ("b", 4, 4, 6), ("c", 2, 0, 0), ("d", 2, 0, 0))],
        blank_key=True)

    tie = ("WHERE { VALUES ?k { <urn:tie> <urn:tie> } "
           "OPTIONAL { ?k <urn:eq> ?v . ?k <urn:copy> ?c } }")
    equal = [literal("+1"), literal("01"), literal(1), literal(1, "int")]
    add("tie-bag", "SELECT ?v ?c " + tie, "v c",
        [dict(v=v, c=iri(c)) for v in equal for c in ("a", "b")] * 2)
    add("tie-groups", "SELECT ?v (COUNT(*) AS ?n) " + tie + " GROUP BY ?v", "v n",
        [dict(v=v, n=literal(4)) for v in equal])
    add("tie-distinct", "SELECT (COUNT(DISTINCT ?v) AS ?n) (SUM(DISTINCT ?v) AS ?s) "
        "(SUM(DISTINCT (?v + 0)) AS ?computed) " + tie, "n s computed",
        [dict(n=literal(4), s=literal(4), computed=literal(1))])
    add("tie-extrema", "SELECT (MIN(?v) AS ?lo) (MAX(?v) AS ?hi) " + tie, "lo hi",
        [dict(lo=literal("+1"), hi=literal(1))], "lexical")

    grouped = "SELECT ?v (COUNT(*) AS ?n) WHERE { ?k <urn:group> ?v } GROUP BY ?v"
    add("nested-keys", grouped, "v n", [dict(v=literal(v), n=literal(n))
                                        for v, n in ((1, 1), (10, 3), (2, 2))])
    weighted = "(SUM(?v * ?n) AS ?weighted) WHERE { { " + grouped + " } }"
    add("nested-weight", "SELECT " + weighted, "weighted", [dict(weighted=literal(35))])
    add("nested-fold", f"SELECT (SUM(IF(?v = 1, {MAX}, IF(?v = 10, -1, 1))) AS ?s) " + weighted,
        "s weighted", [dict(s=literal(MAX), weighted=literal(35))], "encounter")
    return dict(sorted(result.items()))


def source():
    fixture.registered()
    return (fixture.HERE / "source.nt").read_bytes() + (HERE / "extra.nt").read_bytes()
