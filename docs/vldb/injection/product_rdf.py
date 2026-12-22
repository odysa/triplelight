"""Degree-preserving RDF realizations of two product-probe lower bounds."""
from collections import Counter
from itertools import combinations
from math import prod

from .product_exhaust import leaves
from ..cardinality import volume_cases, volume_packet
from ..cardinality.capture import canonical
from audit_pack import require
from prepare import digest

EDGE = "<urn:probe:link>"
HOST = "<urn:probe:control>"
TAG = "<urn:probe:tag>"
ALIAS = "<urn:probe:alias>"
INTEGER = volume_packet.INTEGER
LEXICAL = [f'"{n}"^^<{INTEGER}>' for n in ("01", "1")]
VALUES = LEXICAL + ['"one"@en', '"one"@fr', '"one"@x-wdbench', '"01"^^<urn:probe:code>']
RENAMED = ["<urn:wdbench:13741626:object:7>", "<urn:wdbench:13741626:object:%37>"]


def nodes(i):
    return [f"<urn:probe:{i}:{role}>" for role in "uvabcw"]


def graph(bits):
    triples = []
    for i, live in enumerate(bits):
        u, v, a, b, c, w = nodes(i)
        triples.extend(((u, EDGE, a if live else b), (v, EDGE, b if live else a),
                        (a, EDGE, c), (c, EDGE, w)))
    triples.extend((HOST, TAG, obj) for obj in VALUES)
    triples.extend((HOST, ALIAS, obj) for obj in RENAMED)
    require(len(set(triples)) == len(triples), "duplicate graph input")
    return triples


def degrees(triples):
    left = Counter((s, p) for s, p, _ in triples)
    right = Counter((p, o) for _, p, o in triples)
    return digest(canonical([sorted(left.items()), sorted(right.items())]))


def term(value):
    if value.endswith("@x-wdbench"):
        return {"type": "literal", "value": "one", "xml:lang": "x-wdbench"}
    return volume_packet.json_term(value)


def expected(names, rows):
    columns = sorted(name.removeprefix("?") for name in names)
    require(len(set(columns)) == len(columns), "duplicate projected column")
    result = []
    for row in rows:
        values = {k.removeprefix("?"): term(v) for k, v in row.items()}
        require(values.keys() <= set(columns), "binding outside projection")
        result.append(values)
    data = {"head": {"vars": columns}, "results": {"bindings": sorted(result, key=canonical)}}
    return volume_packet.typed(canonical(data), False)


def questions(triples, catalog, bits):
    rows = [dict(s=s, p=p, o=o) for s, p, o in triples]
    yield "graph", "control", "SELECT * WHERE { ?s ?p ?o }", expected(["s", "p", "o"], rows)
    for role, factors in catalog.items():
        key = f"v{role}"
        row = {}
        patterns = {name: [] for name in ("direct", "plus", "inverse")}
        for slot, factor in enumerate(factors):
            u, _, a, _, c, w = nodes(factor)
            x, y = f"?x{slot}", f"?y{slot}"
            row.update({x: a, y: c})
            for kind, route in (("direct", (x, EDGE, y)), ("plus", (x, ("+", EDGE), y)),
                                ("inverse", (y, ("^", ("+", EDGE)), x))):
                patterns[kind].extend(((u, EDGE, x), route, (y, EDGE, w)))
        n = prod(bits[i] for i in factors)
        answers = [row] if n else []
        for kind, atoms in patterns.items():
            query = volume_cases.text(atoms)
            require(volume_cases.explicit(triples, atoms) == answers, "product/explicit graph mismatch")
            yield f"{key}-{kind}", kind, query, expected(row, answers)
        count = volume_cases.text(patterns["plus"]).replace("SELECT *", "SELECT (COUNT(*) AS ?n)")
        yield key + "-count", "count", count, expected(["n"], [{"n": f'"{n}"^^<{INTEGER}>'}])
    yield from controls()


def controls():
    def cases():
        yield "iris", f"{HOST} {ALIAS} ?v", RENAMED
        yield "literal", f"{HOST} {TAG} ?v", VALUES
        yield "duplicate", f"{HOST} ({TAG}|{TAG}) ?v", VALUES * 2
        yield "set", f"{HOST} ({TAG}|{TAG})+ ?v", VALUES
        yield "lexical", f"{HOST} {TAG} ?v FILTER(sameTerm(?v, {LEXICAL[0]}))", LEXICAL[:1]
        yield "numeric", f"{HOST} {TAG} ?v FILTER(?v = 1)", LEXICAL

    for key, body, terms in cases():
        query = "SELECT * WHERE { " + body + " }"
        yield key, "control", query, expected(["v"], [dict(v=x) for x in terms])
    projection = f"SELECT (?v AS ?alias) WHERE {{ {HOST} {TAG} ?v }}"
    yield "rename", "control", projection, expected(["alias"], [dict(alias=v) for v in VALUES])
    optional = f"SELECT * WHERE {{ {HOST} {TAG} ?v OPTIONAL {{ ?v {EDGE} ?other }} }}"
    yield "unbound", "control", optional, expected(["v", "other"], [dict(v=x) for x in VALUES])


def roster():
    catalog = leaves(5)
    yield "leaf-empty", catalog, [0] * 8
    yield "leaf-all", catalog, [1] * 8
    for j in range(4):
        yield f"leaf-hit-{j}", catalog, [int(i != j) for i in range(4)] + [1] * 4
        yield f"leaf-contrast-{j}", catalog, [1] * 4 + [int(i == j) for i in range(4)]
    bundle = dict(enumerate(combinations(range(4), 2)))
    yield "pair-empty", bundle, [0] * 4
    for rank, term in bundle.items():
        yield f"pair-hit-{rank}", bundle, [int(i in term) for i in range(4)]


def suites():
    signatures = {}
    for name, catalog, values in roster():
        triples = graph(values)
        signature = degrees(triples)
        group = name.split("-")[0]
        require(signatures.setdefault(group, signature) == signature, "changed degree statistics")
        source = "".join(" ".join(t) + " .\n" for t in triples).encode()
        cases = list(questions(triples, catalog, values))
        queries = [q for _, _, q, _ in cases]
        require(len({label for label, *_ in cases}) == len(cases), "duplicate question")
        metadata = dict(triples=len(triples), degrees=signature, source_sha256=digest(source),
                        queries=len(queries), requests_sha256=digest(canonical(queries)),
                        expected={label: (kind, answer) for label, kind, _, answer in cases})
        yield name, source, cases, metadata
