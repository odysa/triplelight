"""Retain all normalized WDBench path queries, plus injective and collapsed IRI renamings."""
from collections import Counter
from dataclasses import dataclass
from itertools import islice
import re

from . import volume_cases, volume_plan
from .capture import canonical
from audit_pack import require, same
from prepare import digest
from sensitivity import Pattern

IMAGES = ("original", "injective", "collapsed")
SOURCE_CAP = 100_000
SYMBOLS = [f"<https://example.org/volume/{i}>" for i in range(12)]
PREFIX = "SELECT * WHERE "
XSD = '"7"^^<http://www.w3.org/2001/XMLSchema#integer>'
LANG = '"click"@en'


class Expression:
    """Corpus-specific recursive descent, independent of the ARQ/SPARQL parser."""

    def __init__(self, query):
        require(query.isascii() and query.startswith(PREFIX), "wrong input grammar")
        body = query[len(PREFIX):]
        tokens = Pattern.token.findall(body)
        require("".join(tokens) == body, "unknown token")
        self.tokens = [None, *(word for word in reversed(tokens) if not word.isspace())]

    def accept(self, token):
        if self.tokens[-1] != token:
            return False
        self.tokens.pop()
        return True

    def term(self, *, iri=False):
        t = self.tokens.pop()
        require(t and (t.startswith("<") or not iri and t.startswith("?x")), "expected term")
        return t

    def unary(self):
        inverse = self.accept("^")
        if self.accept("("):
            p = self.alternative()
            require(self.accept(")"), "unbalanced path")
        elif self.accept("!"):
            p = ("!", self.term(iri=True))
        else:
            p = self.term(iri=True)
        if self.tokens[-1] in ("*", "+", "?"):
            p = (self.tokens.pop(), p)
        return ("^", p) if inverse else p

    def sequence(self):
        p = self.unary()
        while self.accept("/"):
            p = ("/", p, self.unary())
        return p

    def alternative(self):
        p = self.sequence()
        while self.accept("|"):
            p = ("|", p, self.sequence())
        return p

    def atoms(self):
        require(self.accept("{"), "missing block")
        parts = []
        while not self.accept("}"):
            a = self.term()
            p = self.term() if self.tokens[-1].startswith("?x") else self.alternative()
            b = self.term()
            parts.append((a, p, b))
            if not self.accept("."):
                require(self.tokens[-1] == "}", "missing separator")
        require(parts and self.tokens == [None], "incomplete parse")
        return parts


def labels(p):
    if isinstance(p, str):
        if p.startswith("<"):
            yield p
    else:
        for child in p[1:]:
            yield from labels(child)


def signature(texts):
    endpoints, predicates = Counter(), Counter()
    for query in texts:
        for a, p, b in Expression(query).atoms():
            endpoints.update(t for t in (a, b) if t.startswith("<"))
            predicates.update(labels(p))
    return endpoints, predicates


def image(query, kind):
    if kind == "original":
        return query
    require(kind in IMAGES, "unexpected image")
    mapping = {}

    def iri(match):
        term = match.group()
        if term not in mapping:
            require(kind == "collapsed" or len(mapping) < len(SYMBOLS), "more than twelve distinct names")
            mapping[term] = SYMBOLS[0 if kind == "collapsed" else len(mapping)]
        return mapping[term]

    return re.sub(r"<[^>]+>", iri, query)


def graph(queries, kind):
    """Retain a common typed shape and make every collapsed query nonempty."""
    if kind == "original":
        nodes, edges = signature(queries)
        x, y, z = (t for t, _ in nodes.most_common(3))
        roles = [p for p, _ in edges.most_common(8)]
    else:
        x, y, z = SYMBOLS[:3]
        roles = SYMBOLS[:8] if kind == "injective" else SYMBOLS[:2]
    p, q = roles[:2]
    edges = [(x, p, x), (y, p, XSD), (z, q, LANG), (x, q, "_:only")]
    for i, relation in enumerate(roles):
        edges.extend([(x, relation, y), (y, relation, z if i % 2 else x), (z, relation, x)])
    require(len(set(edges)) == len(edges), "duplicate graph fact")
    return edges


def answers(db, query):
    rows = [{}]
    for a, path, b in Expression(query).atoms():
        if not isinstance(path, str) and path[0] == "*" and path[1][0] == "!":
            # The only negated set in this corpus excludes one forward property
            # below *. Alternative multiplicities vanish inside that operator.
            remaining = sorted({p for _, p, _ in db} - {path[1][1]})
            require(remaining, "empty negated property set")
            use = remaining[0]
            for prop in remaining[1:]:
                use = ("|", use, prop)
            path = ("*", use)
        require("!" not in str(path), "unhandled negated property set")
        expanded = volume_cases.extend(db, rows, (a, path, b))
        rows = list(islice(expanded, SOURCE_CAP + 1))
        require(len(rows) <= SOURCE_CAP, "explicit expansion limit")
    return rows


@dataclass
class Panel:
    graph: list
    keys: list
    cases: list

    def nt(self):
        return "".join(" ".join(t) + " .\n" for t in self.graph).encode()

    def payload(self, indices):
        return "".join(self.cases[i][0] + "\n" for i in indices).encode()

    def profile(self):
        counts = [len(rows) for _, rows in self.cases]
        return dict(cases=len(self.cases), graph_sha256=digest(self.nt()), triples=len(self.graph),
                    queries_sha256=digest(self.payload(range(len(counts)))),
                    order_sha256=digest(canonical(self.keys)), lengths_sha256=digest(canonical(counts)),
                    empty=counts.count(0), peak=max(counts), rows=sum(counts))


def panel(checkout, kind, registration):
    source = volume_plan.selected(checkout)
    require(same(list(source), volume_plan.PATHS), "unexpected path order")
    queries = [image(v.query.decode("ascii"), kind) for v in source.values()]
    db = graph(queries, kind)
    data = Panel(db, list(source), [(q, answers(db, q)) for q in queries])
    if kind == "original":
        require(data.profile()["queries_sha256"] == registration["all_input_sha256"], "changed queries")
    return data
