"""Named, fixed path probes. Both nested subsets receive identical SPARQL bytes."""
from hashlib import sha256
import json

from yago_source import require

Y = "http://yago-knowledge.org/resource/"
S = "http://schema.org/"
R = "http://www.w3.org/2000/01/rdf-schema#"
TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
SUB = R + "subClassOf"
LABEL = R + "label"
POP = Y + "populationNumber"
NEAR = Y + "neighbors"
CAP = Y + "capital"
LOC = S + "location"
GEO = S + "geo"
BORN = S + "birthDate"
PAGE = S + "mainEntityOfPage"
BELGIUM = Y + "Belgium"
GERMANY = Y + "Germany"
MISSING = "urn:triplelight:yago:absent"
XSD = "http://www.w3.org/2001/XMLSchema#"
LEFT = (BELGIUM, GERMANY, Y + "France", Y + "Japan", BELGIUM, MISSING)
RIGHT = (GERMANY, Y + "France", Y + "Italy", BELGIUM, BELGIUM, MISSING)
LANG = (("Belgium", "en"), ("Belgique", "fr"), ("Belgique", "fr"), ("België", "nl"), ("Belgium", "fr"))
ORDERED = {"ordered-airports"}


def query_pairs():
    def values(variable, names):
        terms = " ".join(f"<{name}>" for name in names)
        return f"VALUES ?{variable} {{ {terms} }}"

    def select(projection, where):
        return f"SELECT {projection} WHERE {{ {where} }}"

    def count(where):
        return select("(COUNT(*) AS ?n)", where)

    yield "predicates", "SELECT ?p (COUNT(*) AS ?n) WHERE { ?s ?p ?o } GROUP BY ?p"
    yield "root", count(f"?c <{SUB}>+ <{S}Thing>")
    yield "root-zero", count(f"?c <{SUB}>* <{S}Thing>")
    yield "ancestors", select("?c", f"<{S}Airport> <{SUB}>+ ?c")
    airport = f"?c <{SUB}>+ <{S}Airport>"
    yield "descendants", select("?c", airport)
    yield "ordered-airports", select("?c", airport) + " ORDER BY STR(?c) LIMIT 7 OFFSET 1"
    yield "inverse-descendants", select("?c", f"<{S}Airport> ^<{SUB}>+ ?c")
    yield "absent", count(f"?c <{SUB}>+ <{MISSING}>")

    classes = f"?e <{TYPE}> ?c . ?t <{TYPE}> <{R}Class> . ?c <{SUB}>+ ?t"
    yield "typed-targets", count(classes)
    person = f"?e <{TYPE}> ?c . ?c <{SUB}>* <{S}Person> . ?e <{BORN}> ?d"
    yield "births", select("?e ?d", person)
    yield "births-count", count(person)
    yield "birth-labels", count(person + f" . ?e <{LABEL}> ?name")
    yield "birth-nationalities", count(person + f" . ?e <{S}nationality> ?country")
    places = f"?e <{TYPE}> ?c . ?c <{SUB}>* <{S}Place> . ?e <{GEO}> ?point"
    yield "place-points", select("?e ?point", places)
    yield "place-names", count(places + f" . ?e <{LABEL}> ?name")

    yield "location", select("?e", f"?e <{LOC}>+ <{GERMANY}>")
    yield "inverse-location", select("?e", f"<{GERMANY}> ^<{LOC}>+ ?e")
    located = f"?x <{POP}> ?p . ?y <{CAP}> ?c . ?x <{LOC}>+ ?y"
    yield "located", select("?x ?y", located)
    yield "located-count", count(located)
    anchors = f"{values('x', LEFT)} {values('y', RIGHT)}"
    yield "duplicates", select("?x ?y", f"{anchors} ?x <{NEAR}>+ ?y")
    yield "duplicates-count", count(f"{anchors} ?x <{NEAR}>+ ?y")
    yield "duplicates-inverse", select("?x ?y", f"{anchors} ?y ^<{NEAR}>+ ?x")
    yield "cycles", select("?x", f"{values('x', LEFT)} ?x <{NEAR}>+ ?x")
    yield "absent-cycle", count(f"<{MISSING}> <{NEAR}>+ <{MISSING}>")
    yield "capital-pairs", count(f"?x <{CAP}> ?a . ?y <{CAP}> ?b . ?x <{NEAR}>+ ?y")
    yield "capital-points", count(f"?x <{CAP}> ?a . ?y <{GEO}> ?b . ?y ^<{NEAR}>+ ?x")

    yield "labels", select("?name", f"<{BELGIUM}> <{LABEL}> ?name")
    yield "japanese", select("?name", f'<{BELGIUM}> <{LABEL}> ?name . FILTER(LANG(?name) = "ja")')
    tags = " ".join(f'"{text}"@{lang}' for text, lang in LANG)
    literals = f"VALUES ?name {{ {tags} }}"
    yield "label-targets", select("?e ?name", f"{literals} ?e <{LABEL}>+ ?name")
    yield "label-inverse", select("?e ?name", f"{literals} ?name ^<{LABEL}>+ ?e")
    yield "literal-identity", select("?name ?v", f'{literals} ?name <{LABEL}>* ?v')
    yield "language-miss", select("?e", f'?e <{LABEL}>+ "Belgium"@fr')
    yield "population", select("?p", f"<{BELGIUM}> <{POP}> ?p")
    yield "large-population", count(f"?e <{POP}> ?p . FILTER(?p >= 10000000)")
    yield "creation-date", select("?d", f"<{BELGIUM}> <{S}dateCreated> ?d")
    yield "offset-date", select("?e", f'?e <{S}dateCreated> ?d . FILTER(?d = '
                                        f'"1830-10-04T02:00:00+02:00"^^<{XSD}dateTime>)')
    yield "page-literals", select("?page", f"<{BELGIUM}> <{PAGE}> ?page")
    yield "pages-after-path", count(f"?e <{LOC}>+ <{GERMANY}> . ?e <{PAGE}> ?page")


def cases():
    pairs = list(query_pairs())
    require(len(dict(pairs)) == len(pairs) and all(q.startswith("SELECT ") and len(q.splitlines()) == 1
                                                  for _, q in pairs), "invalid query definitions")
    return dict(pairs)


def template(name, query):
    return dict(label=name, ordered=name in ORDERED, sha256=sha256(query.encode()).hexdigest())


def encoded(data):
    return (json.dumps(data, sort_keys=True, indent=2) + "\n").encode()
