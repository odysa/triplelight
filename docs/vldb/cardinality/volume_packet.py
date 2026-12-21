"""A portable original typed SPARQL packet for the path multiplicity boundaries."""
import argparse
from pathlib import Path
import re

from . import volume_cases as cases
from .capture import canonical
from .fixtures import A, B, C, D, P, Q, R, MISS, XSD
from audit_pack import require
from prepare import digest
from bench.vldb.run_queries import canonical as typed

X, Y = "?x", "?y"
GRAPH = [
    (A, P, B), (A, P, C), (B, P, D), (C, P, D),
    (A, Q, B), (B, Q, B), (C, Q, A),
    (D, R, XSD), (D, R, '"b"@en'), (D, R, '"b"@fr'),
]
INTEGER = "http://www.w3.org/2001/XMLSchema#integer"


def probes():
    seq = ("/", P, P)
    alt = ("|", ("/", P, ("*", Q)), ("/", Q, ("*", P)))
    patterns = {
        "graph": [(X, "?p", Y)],
        "direct": [(A, P, X)],
        "duplicate": [(A, ("|", P, P), X)],
        "overlap": [(A, ("|", P, Q), X)],
        "overlap-reverse": [(X, ("|", P, Q), B)],
        "nested": [(A, alt, X)],
        "duplicate-plus": [(A, ("+", ("|", P, P)), X)],
        "duplicate-option": [(A, ("?", ("|", P, P)), X)],
        "diamonds": [(A, seq, X)],
        "diamonds-plus": [(A, ("+", seq), X)],
        "diamonds-optional": [(A, ("?", seq), X)],
        "product": [(A, ("|", P, Q), X), (X, P, D), (D, R, Y)],
        "mixed": [(A, ("+", P), X), (X, R, Y)],
        "reflexive": [(X, ("?", Q), X)],
        "absent-star-start": [(MISS, ("*", P), X)],
        "absent-star-end": [(X, ("*", P), MISS)],
        "absent-option-start": [(MISS, ("?", P), X)],
        "absent-option-end": [(X, ("?", P), MISS)],
        "absent-plus": [(MISS, ("+", P), X)],
        "absent-sequence": [(X, ("/", ("*", P), ("*", Q)), MISS)],
        "absent-join": [(X, ("*", P), MISS), (X, ("*", Q), X)],
    }
    for name, atoms in patterns.items():
        yield name, cases.text(atoms), cases.explicit(GRAPH, atoms)
    for name in ("duplicate", "overlap", "nested"):
        [(a, (_, p, q), b)] = patterns[name]
        union = f"{{ {a} {cases.term(p)} {b} }} UNION {{ {a} {cases.term(q)} {b} }}"
        yield name + "-union", "SELECT * WHERE { " + union + " }", cases.explicit(GRAPH, patterns[name])
    for op, symbol in (("option", "?"), ("star", "*")):
        text = "SELECT * WHERE { VALUES ?x { " + MISS + " } ?x " + P + symbol + " ?x }"
        yield "values-" + op, text, []
    for name in ("duplicate", "overlap", "nested", "diamonds", "product", "absent-star-start", "absent-join"):
        count = len(cases.explicit(GRAPH, patterns[name]))
        query = cases.text(patterns[name]).replace("SELECT *", "SELECT (COUNT(*) AS ?n)")
        yield name + "-count", query, [{"?n": f'"{count}"^^<{INTEGER}>'}]


def json_term(value):
    """Only our ASCII IRI and simple canonical literal vocabulary."""
    if value.startswith("<") and value.endswith(">"):
        return {"type": "uri", "value": value[1:-1]}
    match = re.fullmatch(r'"(\w+)"(?:@([a-z]+)|\^\^<([^>]+)>)', value)
    require(match is not None, "unknown fixture term")
    term, language, datatype = match.groups()
    result = {"type": "literal", "value": term}
    if language:
        result["xml:lang"] = language
    else:
        result["datatype"] = datatype
    return result


def answer(query, rows):
    names = ["n"] if "COUNT(" in query else sorted(set(re.findall(r"\?([a-z])", query)))
    bindings = []
    for row in rows:
        require(sorted(k[1:] for k in row) == names, "variable disagreement")
        bindings.append({k[1:]: json_term(v) for k, v in row.items()})
    bindings.sort(key=canonical)
    return {"head": {"vars": names}, "results": {"bindings": bindings}}


def packet():
    graph = "".join(" ".join(t) + " .\n" for t in GRAPH).encode()
    questions, answers, records = {}, {}, []
    for label, query, rows in probes():
        require(label not in questions and "\n" not in query, "ambiguous question")
        questions[label] = query
        answers[label] = answer(query, rows)
        records.append(dict(label=label, sha256=digest(query.encode()), ordered=False,
                            status="ok", typed=typed(canonical(answers[label]), False)))
    manifest = dict(format="path-multiplicity-v1", nt=digest(graph), triples=len(GRAPH), cases=records,
                    method="explicit-pair-bag", reference_version=1,
                    answers_sha256=digest(canonical(answers)))
    return {"graph.nt": graph, "queries.json": canonical(questions), "answers.json": canonical(answers),
            "manifest.json": canonical(manifest)}


def write(folder):
    folder.mkdir()
    for name, content in packet().items():
        (folder / name).write_bytes(content)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("output", type=Path)
    write(args.parse_args().output)
