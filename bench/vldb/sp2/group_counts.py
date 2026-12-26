"""Generate and independently grade eight grouped variants of SP²Bench Q4."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

from answers import XSD, cell, unique
from prepare import digest, queries, require


GRAPHS = {
    100000: "849bcddfed6f79f6a3d3a39a5eafa79945c0e34b060c35b3026e541fc74340ee",
    1000000: "bca8c1206c53fee84dda0ffce13ef1f897ef609ef92dc324abd7f628beadfcb6",
}
GROUPS = ("name1", "name2")
FIELDS = ("witnesses", "partners", "journals")
VARIANTS = {"mixed": FIELDS, "bag": FIELDS[:1], "partners": FIELDS[1:2], "keys": FIELDS[2:]}
TYPE = b"<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
ARTICLE = b"<http://localhost/vocabulary/bench/Article>"
CREATOR = b"<http://purl.org/dc/elements/1.1/creator>"
NAME = b"<http://xmlns.com/foaf/0.1/name>"
JOURNAL = b"<http://swrc.ontoware.org/ontology#journal>"


def requests(root):
    """Retain the exact upstream body. Also expose a two-subquery ARQ control."""
    queries(root)  # Check the complete archive's query manifest before relying on its shape.
    original = (root / "sp2b/queries/q4.sparql").read_text()
    marker = "SELECT DISTINCT ?name1 ?name2"
    require(original.count(marker) == 1, "changed projection")
    lines = original.rstrip().splitlines()
    start = lines.index("WHERE {") + 1
    end = next(i for i, line in enumerate(lines) if line.startswith("  FILTER "))
    require(end == start + 8, "changed body")
    arms = []
    for name, indexes in zip(GROUPS, ((0, 2, 3, 6), (1, 4, 5, 7))):
        arms.append("  { SELECT ?journal ?" + name + " WHERE {")
        arms.extend(lines[start + i] for i in indexes)
        arms.append("  } }")
    split = "\n".join(lines[:start] + arms + lines[end:])
    for group, other in (GROUPS, GROUPS[::-1]):
        terms = dict(witnesses="*", partners="DISTINCT ?" + other, journals="DISTINCT ?journal")
        for case, fields in VARIANTS.items():
            columns = " ".join(f"(COUNT({terms[k]}) AS ?{k})" for k in fields)
            projection = f"SELECT ?{group} {columns}"
            tail = f"\nGROUP BY ?{group}\n"
            yield f"{group}-{case}", tuple(
                text.rstrip().replace(marker, projection) + tail for text in (original, split)
            )


def incidence(lines):
    """Read only the four predicates in the pinned N-Triples expansions."""
    articles = set()
    creators, names, journals = (defaultdict(set) for _ in range(3))
    for line in lines:
        require(line.endswith(b" .\n"), "unexpected triple framing")
        s, p, o = line[:-3].split(b" ", 2)
        if p == TYPE and o == ARTICLE:
            articles.add(s)
        elif p == CREATOR:
            creators[s].add(o)
        elif p == JOURNAL:
            journals[s].add(o)
        elif p == NAME:
            value = o.removesuffix(b"^^<" + XSD.encode() + b"string>")
            require(value[:1] == value[-1:] == b'"', "expected xsd:string")
            names[s].add(json.loads(value.decode("utf-8")))
    bags = defaultdict(Counter)
    for article in articles:
        for creator in creators.get(article, ()):
            for name in names.get(creator, ()):
                for journal in journals.get(article, ()):
                    bags[journal][name] += 1
    return bags


def enumerate_groups(bags, group):
    """Enumerate all distinct ordered pairs per journal with their bag weights."""
    weights, journals = Counter(), Counter()
    partners = defaultdict(set)
    for names in bags.values():
        present = set()
        for x, y in combinations(sorted(names, reverse=group == "name2"), 2):
            weights[x] += names[x] * names[y]
            partners[x].add(y)
            present.add(x)
        journals.update(present)
    return {name: (weights[name], len(partners[name]), journals[name]) for name in weights}


def project(rows, fields):
    indices = tuple(FIELDS.index(field) for field in fields)
    return {key: tuple(row[i] for i in indices) for key, row in rows.items()}


def fingerprint(rows, schema):
    """Stable across term-ID assignments, output orders and JSON formatting."""
    h = sha256()

    def add(row):
        h.update(json.dumps(row, ensure_ascii=True, separators=(",", ":")).encode() + b"\n")

    add(["grouped91-srj-v1", schema, [XSD + "string"] + [XSD + "integer"] * (len(schema) - 1)])
    for key in sorted(rows):
        add([key, *map(str, rows[key])])
    return dict(rows=len(rows), digest=h.hexdigest())


def verify(doc, schema, expected):
    require(doc.keys() == {"head", "results"} and doc["results"].keys() == {"bindings"}, "result shape")
    head = doc["head"]
    require(head.keys() <= {"vars", "link"} and head["vars"] == schema, "projection")
    links = head.get("link", [])
    require(isinstance(links, list) and all(isinstance(x, str) and x for x in links), "head links")
    pending = dict(expected)
    bindings = doc["results"]["bindings"]
    require(isinstance(bindings, list), "binding list")
    for row in bindings:
        require(row.keys() == set(schema), "binding columns")
        label = cell(row[schema[0]])
        require(label[0] == "literal" and label[2] == XSD + "string", "group datatype")
        name = label[1]
        require(name in pending, "extra or duplicate group")
        for column, number in zip(schema[1:], pending.pop(name), strict=True):
            require(cell(row[column]) == ("literal", str(number), XSD + "integer"), "count term")
    require(not pending, "missing group")


def grade(bags, folders):
    for group in GROUPS:
        rows = enumerate_groups(bags, group)
        for variant, fields in VARIANTS.items():
            schema = [group, *fields]
            answers = project(rows, fields)
            name = f"{group}-{variant}"
            for folder in folders:
                raw = (folder / (name + ".json")).read_bytes()
                verify(json.loads(raw, object_pairs_hook=unique), schema, answers)
            yield name, fingerprint(answers, schema)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="private output of prepare.py")
    parser.add_argument("scale", type=int, choices=GRAPHS)
    parser.add_argument("--emit", type=Path, help="new directory for queries and reference digests")
    parser.add_argument("--check", action="append", type=Path, default=[], help="eight SPARQL JSON results")
    args = parser.parse_args()
    graph = args.root / str(args.scale) / "graph.nt"
    require(digest(graph) == GRAPHS[args.scale], "different source graph")
    if args.emit:
        args.emit.mkdir()
        for name, (direct, split) in requests(args.root):
            (args.emit / (name + ".rq")).write_bytes(direct.encode())
            (args.emit / (name + ".arq.rq")).write_bytes(split.encode())
    with graph.open("rb") as stream:
        summary = dict(grade(incidence(stream), args.check))
    result = json.dumps(summary, sort_keys=True)
    if args.emit:
        (args.emit / "expected.json").write_text(result + "\n")
    print(result)


if __name__ == "__main__":
    main()
