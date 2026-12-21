"""Freeze positive, negative and repeated-binding probes from an IRI projection."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from run_queries import canonical


def triples(path):
    with path.open("rb") as stream:
        for line in stream:
            if not re.fullmatch(rb"(<[^<>\s]+> ){3}\.\n", line):
                raise ValueError("requires a projected IRI graph")
            s, p, o, _ = line.decode("ascii").split()
            yield s, p, o


def parameters(path):
    # Choose hubs and a pair with a common neighbor before opening any index.
    # Ties use occurrence order in the frozen projection.
    predicates = Counter(p for _, p, _ in triples(path))
    predicate = predicates.most_common(1)[0][0]
    subjects = Counter()
    objects = Counter()
    for s, p, o in triples(path):
        if p == predicate:
            subjects[s] += 1
            objects[o] += 1
    hub = subjects.most_common(1)[0][0]
    sink = objects.most_common(1)[0][0]
    outgoing = sorted({o for s, p, o in triples(path) if p == predicate and s == hub})
    incoming = sorted({s for s, p, o in triples(path) if p == predicate and o == sink})
    if len(outgoing) < 2 or len(incoming) < 2:
        raise ValueError("fixture needs two distinct incident edges in both directions")
    return predicate, hub, sink, outgoing, incoming


def cases(path):
    p, hub, sink, out, inc = parameters(path)
    other = "<urn:tl:absent:node>"
    yield "forward", f"SELECT ?o WHERE {{ {hub} {p} ?o }}"
    yield "reverse", f"SELECT ?s WHERE {{ ?s {p} {sink} }}"
    yield "edges", f"SELECT ?p WHERE {{ {hub} ?p {out[0]} }}"
    yield "empty", f"SELECT ?s WHERE {{ ?s {p} {other} }}"
    yield "loop", f"SELECT ?s WHERE {{ ?s {p} ?s }}"
    yield "groups", "SELECT ?p (COUNT(*) AS ?n) WHERE { ?s ?p ?o } GROUP BY ?p"
    yield "intersection", f"SELECT ?x WHERE {{ {inc[0]} {p} ?x . {inc[1]} {p} ?x }}"
    yield "inverse", f"SELECT ?x WHERE {{ {out[0]} ^{p} ?x . {out[1]} ^{p} ?x }}"
    yield (
        "common",
        f"SELECT (COUNT(*) AS ?n) WHERE {{ {inc[0]} {p} ?x . {inc[1]} {p} ?x }}",
    )
    yield "triangle", f"SELECT ?x ?y WHERE {{ {hub} {p} ?x, ?y . ?x {p} ?y }}"
    yield "pairs", f"SELECT (COUNT(*) AS ?n) WHERE {{ {hub} {p} ?x, ?y . ?x {p} ?y }}"
    yield "multiplicity", f"SELECT ?o WHERE {{ VALUES ?s {{ {hub} {hub} }} ?s {p} ?o }}"
    yield (
        "outer",
        f"SELECT ?s ?o WHERE {{ VALUES ?s {{ {hub} {other} }} OPTIONAL {{ ?s {p} ?o }} }}",
    )
    yield "filter", f"SELECT ?o WHERE {{ {hub} {p} ?o . FILTER(?o != {out[0]}) }}"
    yield (
        "ordered",
        f"SELECT ?o WHERE {{ {hub} {p} ?o }} ORDER BY STR(?o) LIMIT 7 OFFSET 1",
    )
    yield "two-hops", f"SELECT ?y WHERE {{ {inc[0]} {p}/{p} ?y }}"
    # The direct hit, missing root and self case constrain different paths.
    # In a positive closure the self case requires an actual cycle.
    for name, source, target in [
        ("hit", inc[0], sink),
        ("missing", other, sink),
        ("cycle", inc[0], inc[0]),
    ]:
        yield name, f"SELECT (COUNT(*) AS ?n) WHERE {{ {source} {p}+ {target} }}"
    left = " ".join(inc[:5] + [inc[0], other])
    right = " ".join(out[:5] + [sink, sink, other])
    path = f"VALUES ?s {{ {left} }} VALUES ?o {{ {right} }} ?s {p}+ ?o"
    yield "closure", f"SELECT ?s ?o WHERE {{ {path} }}"
    yield "weighted", f"SELECT (COUNT(*) AS ?n) WHERE {{ {path} }}"
    yield (
        "identity",
        f"SELECT ?s ?o WHERE {{ VALUES ?s {{ {other} {hub} }} ?s {p}* ?o }}",
    )


def digest(path):
    with path.open("rb") as stream:
        h = sha256()
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
        return h.hexdigest()


def oracle(ox, graph, dest):
    # Commit every intended query before invoking the reference engine.
    dest.mkdir()
    probes = list(cases(graph))
    (dest / "queries.json").write_text(
        json.dumps(dict(probes), sort_keys=True, indent=2) + "\n"
    )
    store = ox.Store()
    store.load(path=graph, format=ox.RdfFormat.N_TRIPLES)
    records = []
    with (dest / "proof.jsonl").open("x") as log:
        for label, query in probes:
            order = label == "ordered"
            data = dict(
                label=label, ordered=order, sha256=sha256(query.encode()).hexdigest()
            )
            try:
                answer = store.query(query).serialize(format=ox.QueryResultsFormat.JSON)
                data.update(typed=canonical(answer, order), status="ok")
            except Exception as e:
                data.update(status="reference_error", reason=type(e).__name__)
            records.append(data)
            print(json.dumps(data, sort_keys=True), file=log, flush=True)
    manifest = dict(
        format="iri-suite-v1",
        nt=digest(graph),
        triples=len(store),
        cases=records,
        pyoxigraph=ox.__version__,
    )
    (dest / "manifest.json").write_text(
        json.dumps(manifest, sort_keys=True, indent=2) + "\n"
    )
    print(len(store), len(records), Counter(r["status"] for r in records))


if __name__ == "__main__":
    import pyoxigraph as ox

    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("graph", type=Path)
    args.add_argument("dest", type=Path)
    options = args.parse_args()
    oracle(ox, options.graph, options.dest)
