"""RDF product switches preserving every one- and two-position index prefix cardinality."""
from collections import Counter
from itertools import combinations, product

from . import twins
from .. import product_rdf
from ...cardinality import volume_cases
from ...cardinality.capture import canonical
from audit_pack import require
from prepare import digest

LINK = "<urn:proof:walk>"
TAG = "<urn:proof:tag>"
MARK = '"accepted"@en'


def node(site, part, bit=0):
    return f"<urn:proof:{site}:{part}{bit}>"


def graph(count, positive):
    triples = []
    for i in range(count):
        for a, b, c in product((0, 1), repeat=3):
            if a ^ b ^ c == int(i not in positive):
                triples.append((node(i, "s", a), node(i, "p", b), node(i, "o", c)))
        triples.extend([(node(i, "o"), LINK, node(i, "u")), (node(i, "u"), LINK, node(i, "v")),
                        (node(i, "v"), TAG, MARK)])
    require(len(set(triples)) == len(triples) == count*7, "wrong number of triples")
    return triples


def prefixes(triples):
    parts = []
    for n in (1, 2):
        for slots in combinations(range(3), n):
            hist = Counter(tuple(t[i] for i in slots) for t in triples)
            parts.append((slots, sorted(hist.items())))
    return digest(canonical(parts))


def questions(triples, catalog, positive, bind_first):
    expected = product_rdf.expected
    table = [dict(s=s, p=p, o=o) for s, p, o in triples]
    yield "graph", "control", "SELECT * WHERE { ?s ?p ?o }", expected(["s", "p", "o"], table)
    for label, pair in catalog.items():
        key = f"v{label}"
        row = {}
        patterns = {k: [] for k in ("sequence", "path", "inverse")}
        for j, i in enumerate(pair):
            x, y = f"?x{j}", f"?y{j}"
            row.update({x: node(i, "o"), y: node(i, "v")})
            for kind, atom in (("sequence", (x, ("/", LINK, LINK), y)),
                               ("path", (x, ("+", LINK), y)), ("inverse", (y, ("^", ("+", LINK)), x))):
                tail = [(y, TAG, MARK), atom] if bind_first else [atom, (y, TAG, MARK)]
                patterns[kind].extend([(node(i, "s"), node(i, "p"), x), *tail])
        answers = [row] if positive.issuperset(pair) else []
        for kind, atoms in patterns.items():
            require(volume_cases.explicit(triples, atoms) == answers, "unexpected bag")
            yield f"{key}-{kind}", kind, volume_cases.text(atoms), expected(row, answers)
        count = volume_cases.text(patterns["path"]).replace("SELECT *", "SELECT (COUNT(*) AS ?n)")
        term = f'"{len(answers)}"^^<{product_rdf.INTEGER}>'
        yield key + "-count", "count", count, expected(["n"], [{"n": term}])


def fixtures():
    sat = twins.construct([(1, 1, 1)])
    yes = {row[0] for row in sat.clauses}
    yield "yes-empty", sat.pairs, set()
    yield "yes-omit-x", sat.pairs, {1, sat.literals[1][0]}
    yield "yes-omit-w", sat.pairs, {0, *yes}
    no = twins.construct([(1, 1, 1), (-1, -1, -1)])
    yield "no-empty", no.pairs, set()
    yield "no-omit-w", no.pairs, {0, *(row[0] for row in no.clauses)}
    yield "no-positive", no.pairs, set(range(12))


def suites(*, bind_first=False):
    signatures = {}
    for label, pairs, positive in fixtures():
        count = 1 + max(max(pair) for pair in pairs.values())
        require(positive.issubset(range(count)), "unknown active vertex")
        triples = graph(count, positive)
        signature = prefixes(triples)
        require(signatures.setdefault(count, signature) == signature, "changed index prefixes")
        source = "".join(" ".join(t) + " .\n" for t in triples).encode()
        cases = list(questions(triples, pairs, positive, bind_first))
        queries = [q for _, _, q, _ in cases]
        require(len({name for name, *_ in cases}) == len(cases), "duplicate question")
        meta = dict(triples=len(triples), vertices=count, prefix_sha256=signature, source_sha256=digest(source),
                    queries=len(queries), requests_sha256=digest(canonical(queries)),
                    expected={k: (kind, answer) for k, kind, _, answer in cases})
        yield label, source, cases, meta
