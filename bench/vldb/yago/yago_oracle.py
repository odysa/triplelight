"""Evaluate the fixed graph equations independently of any SPARQL engine."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from typing import NamedTuple

from yago_cases import (BELGIUM, BORN, CAP, GEO, GERMANY, LABEL, LANG, LEFT, LOC, MISSING, NEAR,
                        ORDERED, PAGE, POP, R, RIGHT, S, SUB, TYPE, XSD)
from yago_source import require


class Literal(NamedTuple):
    text: str
    datatype: str
    language: str | None = None


def term(value):
    if isinstance(value, str):
        return {"type": "uri", "value": value}
    cell = {"type": "literal", "value": value.text}
    if value.language:
        cell["xml:lang"] = value.language
    elif value.datatype != XSD + "string":
        cell["datatype"] = value.datatype
    return cell


def signature(columns, rows, ordered=False):
    """Same byte contract as run_queries.canonical, here starting with typed Python terms."""
    require(list(columns) == sorted(columns), "columns must be in variable order")
    digest = sha256(json.dumps(columns).encode())
    wires = []
    for row in rows:
        require(len(row) == len(columns), "wrong result width")
        cells = [term(value) for value in row]
        wires.append(json.dumps(cells, sort_keys=True, separators=(",", ":")).encode())
    for wire in wires if ordered else sorted(wires):
        digest.update(b"\n" + wire)
    return [len(wires), digest.hexdigest()]


def count(n):
    return signature(["n"], [[Literal(str(n), XSD + "integer")]])


def unary(values, name, ordered=False):
    return signature([name], ([x] for x in values), ordered)


def walk(edges, start, star=False):
    """Positive length includes the start only via a real cycle."""
    reached = {start} if star else set()
    pending = list(edges.get(start, ()))
    while pending:
        v = pending.pop()
        if v not in reached:
            reached.add(v)
            pending.extend(edges.get(v, ()))
    return reached


DATE = S + "dateCreated"
NATION = S + "nationality"


class Graph:
    """Retain graph edges and only the literal payloads needed by the fixed probes."""
    def __init__(self, quads, ox):
        predicates = (SUB, LOC, TYPE, NEAR, GEO, BORN, CAP, DATE, POP, NATION, LABEL, PAGE)
        self.edges = {p: defaultdict(list) for p in predicates}
        self.descendants = defaultdict(list)
        self.located = defaultdict(list)
        self.sizes = {p: Counter() for p in (LABEL, PAGE)}
        self.predicates = Counter()
        self.named = defaultdict(list)
        self.present = set()
        wanted = set(LANG)
        for q in quads:
            p, s, obj = q.predicate.value, q.subject.value, q.object
            self.predicates[p] += 1
            if isinstance(obj, ox.Literal):
                value = Literal(obj.value, obj.datatype.value, obj.language)
                key = value.text, value.language
                if key in wanted:
                    self.present.add(key)
                    if p == LABEL:
                        self.named[key].append(s)
            else:
                value = obj.value
            if p in self.sizes:
                self.sizes[p][s] += 1
                if s != BELGIUM:
                    continue
            if p in self.edges:
                self.edges[p][s].append(value)
            if p == SUB:
                self.descendants[value].append(s)
            elif p == LOC:
                self.located[value].append(s)

    def inventory(self):
        pairs = ((Literal(str(n), XSD + "integer"), p) for p, n in self.predicates.items())
        return signature(["n", "p"], pairs)

    def members(self, superclass, predicate):
        """Preserve one solution per type edge and per projected literal."""
        accepted = walk(self.descendants, superclass, True)
        for entity, kinds in self.edges[TYPE].items():
            for kind in kinds:
                if kind in accepted:
                    for value in self.edges[predicate].get(entity, ()):
                        yield entity, value

    def taxonomic(self):
        root = walk(self.descendants, S + "Thing")
        yield "root", count(len(root))
        yield "root-zero", count(len(root | {S + "Thing"}))
        yield "ancestors", unary(walk(self.edges[SUB], S + "Airport"), "c")
        airports = walk(self.descendants, S + "Airport")
        yield "descendants", unary(airports, "c")
        yield "ordered-airports", unary(sorted(airports)[1:8], "c", ordered=True)
        yield "inverse-descendants", unary(airports, "c")
        yield "absent", count(len(walk(self.descendants, MISSING)))
        classes = {s for s, values in self.edges[TYPE].items() if R + "Class" in values}
        counts = Counter(c for types in self.edges[TYPE].values() for c in types)
        yield "typed-targets", count(sum(n * len(classes & walk(self.edges[SUB], kind))
                                         for kind, n in counts.items()))

        births = list(self.members(S + "Person", BORN))
        yield "births", signature(["d", "e"], ((d, e) for e, d in births))
        yield "births-count", count(len(births))
        yield "birth-labels", count(sum(self.sizes[LABEL][e] for e, _ in births))
        yield "birth-nationalities", count(sum(len(self.edges[NATION].get(e, ())) for e, _ in births))
        points = list(self.members(S + "Place", GEO))
        yield "place-points", signature(["e", "point"], points)
        yield "place-names", count(sum(self.sizes[LABEL][e] for e, _ in points))

    def spatial(self):
        sites = walk(self.located, GERMANY)
        yield "location", unary(sites, "e")
        yield "inverse-location", unary(sites, "e")
        cap = self.edges[CAP]
        located = [(x, y) for x, populations in self.edges[POP].items()
                   for y in walk(self.edges[LOC], x) for _ in populations for _ in cap.get(y, ())]
        yield "located", signature(["x", "y"], located)
        yield "located-count", count(len(located))
        neighbors = self.edges[NEAR]
        hits = {x: walk(neighbors, x) for x in LEFT}
        pairs = [(x, y) for x in LEFT for y in RIGHT if y in hits[x]]
        yield "duplicates", signature(["x", "y"], pairs)
        yield "duplicates-count", count(len(pairs))
        yield "duplicates-inverse", signature(["x", "y"], pairs)
        yield "cycles", unary([x for x in LEFT if x in hits[x]], "x")
        yield "absent-cycle", count(int(MISSING in hits[MISSING]))
        capitals = points = 0
        for source, witnesses in cap.items():
            for target in walk(neighbors, source):
                capitals += len(witnesses) * len(cap.get(target, ()))
                points += len(witnesses) * len(self.edges[GEO].get(target, ()))
        yield "capital-pairs", count(capitals)
        yield "capital-points", count(points)

    def lexical(self):
        names = self.edges[LABEL][BELGIUM]
        yield "labels", unary(names, "name")
        yield "japanese", unary([value for value in names if value.language == "ja"], "name")
        kind = "http://www.w3.org/1999/02/22-rdf-syntax-ns#langString"
        terms = [(e, Literal(text, kind, tag)) for text, tag in LANG for e in self.named[text, tag]]
        yield "label-targets", signature(["e", "name"], terms)
        yield "label-inverse", signature(["e", "name"], terms)
        ids = [Literal(text, kind, tag) for text, tag in LANG if (text, tag) in self.present]
        yield "literal-identity", signature(["name", "v"], ((x, x) for x in ids))
        yield "language-miss", unary(self.named["Belgium", "fr"], "e")
        yield "population", unary(self.edges[POP][BELGIUM], "p")
        populations = [o for values in self.edges[POP].values() for o in values]
        require(all(o.datatype == XSD + "decimal" for o in populations), "mixed population types")
        yield "large-population", count(sum(Decimal(p.text) >= 10_000_000 for p in populations))
        dates = self.edges[DATE]
        yield "creation-date", unary(dates[BELGIUM], "d")
        ref = datetime(1830, 10, 4, tzinfo=timezone.utc)
        # Only this month can reach 4 October under an XML Schema timezone offset.
        hits = [s for s, values in dates.items() for d in values
                if d.text.startswith("1830-10-") and datetime.fromisoformat(d.text.replace("Z", "+00:00")) == ref]
        yield "offset-date", unary(hits, "e")
        yield "page-literals", unary(self.edges[PAGE][BELGIUM], "page")
        yield "pages-after-path", count(sum(self.sizes[PAGE][s] for s in walk(self.located, GERMANY)))

    def answers(self):
        require(ORDERED == {"ordered-airports"}, "unexpected ordered case")
        yield "predicates", self.inventory()
        yield from self.taxonomic()
        yield from self.spatial()
        yield from self.lexical()
