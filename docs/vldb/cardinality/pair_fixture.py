"""Tiny generated HDTs, explicit subject-pair references and ARQ count mirrors."""
import argparse
from collections import defaultdict
from io import BytesIO
import json
from pathlib import Path

from . import java, pair_plan, pair_wire
from audit_pack import parse, require
from prepare import digest

INTEGER = "http://www.w3.org/2001/XMLSchema#integer"


def iri(token):
    return token if token.startswith('"') else f"<u:{token}>"


def queries():
    def spelling(token):
        return f"?x{'stuxy'.index(token)}" if token.islower() else iri(token)

    for signature in pair_plan.CASES.values():
        atoms = [" ".join(map(spelling, term)) for term in signature.split()]
        text = "SELECT * WHERE { " + " . ".join(atoms) + " }"
        pair_plan.forms(text.encode(), signature)
        yield text


def base():
    graph = [(s, p, o) for s in ("u", "v") for p, o in ("AB", "EF", "GH")]
    graph += [("v", "D", "v"), ("w", "D", "w"), ("u", "D", "v"), ("t", "D", "u"), ("z", "D", "t")]
    graph += [("v", "C", "u"), ("v", "C", "v"), ("v", "C", "z"), ("w", "C", "u"), ("u", "C", "only")]
    return graph


def rectangle(n, a, b):
    graph = base()
    for i in range(n):
        s = f"s{i}"
        graph.append((s, "A", "B"))
        for p, width in (("P", a), ("Q", b)):
            graph.extend((s, p, f"k{j}") for j in range(width))
    return graph


def fixtures():
    yield "empty", [("a", "other", "b")], 8, "count"
    subjects = ["a", "b", "c", "d"]
    graph = [(s, p, o) for s in subjects for p, o in ("AB", "EF", "GH", "CI")]
    graph.extend((s, "D", o) for s in subjects for o in "BFHI")
    yield "role-alias", graph, 8, "count"
    graph = base()
    for s, values in (("u", ["1", "01"]), ("v", ["01"]), ("z", ["01"])):
        graph.extend((s, "P", f'"{value}"^^<{INTEGER}>') for value in values)
        graph.extend((s, "Q", f'"cup"@{language}') for language in ("en", "de"))
    yield "typed", graph, 8, "count"
    yield "irrelevant", rectangle(1, 12, 0), 8, "count"
    yield "width", rectangle(1, 9, 1), 8, "width"
    yield "promotion", rectangle(129, 1, 1), 8, "count"
    yield "capacity", rectangle(1, 32, 28), 32, "count"
    yield "slots", rectangle(1, 32, 32), 32, "slots"
    yield "excess", rectangle(1, 48, 48), 48, "slots"
    yield "promotions", rectangle(128, 3, 3), 8, "promotions"
    yield "work", rectangle(1, 16_385, 16_385), 16_385, "work"


def compare(graph, observed):
    # Deliberately reverse the product order and keep every original object term.
    facts = set(graph)
    require(len(facts) == len(graph), "repeated fixture fact")
    members = {s for s, p, o in facts if (p, o) == ("A", "B")}
    left = {s for s in members if (s, "E", "F") in facts}
    triple = {s for s in left if (s, "G", "H") in facts}
    guards = {s for s, p, o in facts if (p, o) == ("G", "H")}
    loops = {s for s, p, o in facts if (p, o) == ("D", s)}
    edges = [(s, o) for s, p, o in facts if p == "C"]

    def product(roots, condition):
        return sum(1 for _ in roots for u, v in edges if condition(u, v))

    links = defaultdict(set)
    for s, p, o in facts:
        links[s, p].add(o)
    count = sum(len(links[s, "P"] & links[t, "P"]) * len(links[s, "Q"] & links[t, "Q"])
                for s in members for t in members)
    expected = [product(triple, lambda u, v: u in loops), count,
                product(members, lambda u, v: v in members), product(left, lambda u, v: v in guards)]
    raw = [observed["diagonal"]["rows"], observed["primary"]["rows"],
           *(item["rows"] for item in observed["later"])]
    require(raw[0] == expected[0] and raw[2:] == expected[2:]
            and raw[1] in {None, count} and observed["partition_sum"] in {None, count},
            "explicit bag disagreement")
    return expected


def arq(runtime, directory, name, hdt, n, questions, expected):
    indexes = [i for i, size in enumerate(expected) if size <= 200_000]
    payload = "".join(questions[i].replace("SELECT *", "SELECT (COUNT(*) AS ?n)") + "\n" for i in indexes)
    command = [*runtime, "HdtReference", hdt, "10000", "2", "4096", "0"]
    body = java.execute(directory, f"{name}-arq", command, payload.encode())
    stream = BytesIO(body)
    require(stream.readline() == f"ready {n}\n".encode(), "wrong ARQ graph")
    records = []
    for i in indexes:
        status, elapsed, count, size = stream.readline(128).decode().split()
        require(java.numeric(elapsed) > 0 and status == "ok" and count == "1", "incomplete ARQ mirror")
        length = java.numeric(size)
        data = stream.read(length)
        require(len(data) == length, "short ARQ reply")
        row = {"n": {"type": "literal", "datatype": INTEGER, "value": str(expected[i])}}
        result = parse(data)
        require(result["head"]["vars"] == ["n"] and result["results"]["bindings"] == [row], "ARQ difference")
        records.append(dict(index=i, size=expected[i], body_sha256=digest(data)))
    require(not stream.read(), "unconsumed ARQ frames")
    return records


def experiment(tool, directory):
    directory.mkdir()
    runtime = pair_plan.compile_pairs(tool, directory)
    questions = list(queries())
    payload = ("\n".join(questions) + "\n").encode()
    outputs = {}
    for name, graph, width, status in fixtures():
        data = "".join(" ".join(map(iri, triple)) + " .\n" for triple in graph).encode()
        path = directory / f"{name}.nt"
        path.write_bytes(data)
        hdt = path.with_suffix(".hdt")
        java.execute(directory, f"{name}-build", [*runtime, "TinyHdt", path, hdt])
        command = [*runtime, "HdtPairCounts", hdt, str(len(graph)), "fixture", "10", str(width)]
        raw = java.execute(directory, name, command, payload)
        observed = pair_wire.decode(raw, power=10, width=width, fixture=True)
        expected = compare(graph, observed)
        require(observed["domain"]["triples"] == len(graph)
                and observed["primary"]["status"] == status, "different fixture outcome")
        if name == "role-alias":
            require(observed["diagonal"]["role_aliases"] == 4, "failed to separate HDT roles")
        records = arq(runtime, directory, name, hdt, len(graph), questions, expected)
        outputs[name] = dict(graph_sha256=digest(data), stream=raw.decode().splitlines(),
                             expected=expected, counts=records)
    return dict(queries=questions, fixtures=outputs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", type=Path)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(experiment(args.tool, args.directory), indent=2, sort_keys=True))
