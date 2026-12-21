"""Independent FILTER equality microcases. No external graph or query is required."""
import argparse
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path

from answers import XSD, bag


def typed(value, kind):
    return f'"{value}"^^<{XSD}{kind}>'


@dataclass(frozen=True)
class Case:
    left: tuple
    right: tuple
    # Coordinates of true equalities in the cross product, before multiplicities.
    equal: tuple
    left_repeats: int = 1
    right_repeats: int = 1


def cases():
    integer = typed("1", "integer")
    decimal = typed("1.0", "decimal")
    yield "strings", Case(('"x"', '"y"'), (typed("x", "string"), '"z"'), ((0, 0),))
    yield "duplicates", Case(('"x"', '"x"'), ('"x"', '"x"'), ((0, 0), (0, 1), (1, 0), (1, 1)), 2, 3)
    yield "languages", Case(('"go"@en', '"go"@fr', '"go"'),
                            ('"go"@EN', '"go"@de', '"go"'), ((0, 0), (2, 2)))
    yield "mixed", Case(('"1"', integer, typed("true", "boolean")),
                        (decimal, '"1"', typed("1", "boolean")), ((0, 1), (1, 0), (2, 2)))
    yield "numeric", Case((integer, typed("01", "integer"), decimal),
                          (typed("1E0", "double"), decimal),
                          ((0, 0), (0, 1), (1, 0), (1, 1), (2, 0), (2, 1)), 2)
    yield "incompatible", Case((integer,), ('"1"',), ())
    yield "opaque", Case(('"x"^^<urn:opaque>',), ('"y"^^<urn:opaque>',), ())
    nan = typed("NaN", "double")
    yield "nan", Case((nan,), (nan,), ())
    yield "dates", Case((typed("2020-01-01T00:00:00Z", "dateTime"),),
                        (typed("2019-12-31T19:00:00-05:00", "dateTime"),), ((0, 0),))
    yield "resources", Case(("<urn:k>", "_:a", "_:b"), ("_:a", "<urn:k>", "_:c"), ((0, 1), (1, 0)))
    yield "unbound", Case((None, '"x"'), ('"x"',), ((1, 0),))


def node(side, index):
    return f"urn:{side}:{index}"


def graph(case):
    for side, values, times in [("a", case.left, case.left_repeats), ("b", case.right, case.right_repeats)]:
        for i, term in enumerate(values):
            person = f"<{node(side, i)}>"
            for d in range(times):
                doc = f"<urn:{side}:{i}:publication:{d}>"
                yield f"{doc} <urn:type> <urn:{side}> ."
                yield f"{doc} <urn:creator> {person} ."
            if term is not None:
                yield f"{person} <urn:name> {term} ."


def requests(name):
    left = "?p <urn:name> ?l ."
    if name == "unbound":
        left = "OPTIONAL { " + left + " }"
    pattern = ("?x <urn:type> <urn:a> . ?x <urn:creator> ?p . "
               "?y <urn:type> <urn:b> . ?y <urn:creator> ?q . " + left + " ?q <urn:name> ?r . ")
    for label, select in (("pairs", "SELECT ?p ?q"), ("distinct", "SELECT DISTINCT ?p"), ("ask", "ASK")):
        yield label, select + " WHERE { " + pattern + "FILTER(?l = ?r) }"
    if name in ("incompatible", "unbound", "opaque", "nan"):
        yield "coalesce", "SELECT ?p ?q WHERE { " + pattern + "FILTER(COALESCE(?l = ?r, true)) }"


def expected(name, case):
    def row(i, j):
        return {"p": dict(type="uri", value=node("a", i)), "q": dict(type="uri", value=node("b", j))}

    count = Counter({pair: case.left_repeats * case.right_repeats for pair in case.equal})
    answers = {
        "pairs": bag(["p", "q"], [row(i, j) for i, j in count.elements()]),
        "distinct": bag(["p"], [{"p": row(i, 0)["p"]} for i in {left for left, _ in case.equal}]),
        "ask": dict(boolean=bool(case.equal)),
    }
    if name in ("incompatible", "unbound", "opaque", "nan"):
        # The two references return false for integer vs plain string.
        # Preserve their observed convention separately from unbound and
        # unsupported-datatype errors. NaN equality is never reflexive.
        rows = [] if name in ("nan", "incompatible") else [row(i, 0) for i in range(len(case.left))]
        answers["coalesce"] = bag(["p", "q"], rows)
    return answers


def generate(root):
    root.mkdir()
    for name, case in cases():
        out = root / name
        out.mkdir()
        (out / "graph.nt").write_text("\n".join(graph(case)) + "\n")
        for label, query in requests(name):
            (out / (label + ".rq")).write_text(query + "\n")
        (out / "expected.json").write_text(json.dumps(expected(name, case), sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    generate(parser.parse_args().output)
