"""Three generated SELECTs through separate HDT and native graphs."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from factor_diagnostic import write
from factor_hdt_blank import WORKER, attempt, evaluate
from factor_hdt_oracle import ask, compile_worker, interpreter, jvm, verify
from factor_hdt_transfer import bootstrap
from factor_panel import build, release
from factor_scope import digest, require


@dataclass(frozen=True)
class Example:
    query: bytes
    variables: tuple
    facts: frozenset
    expected: dict


def examples():
    p = b"<urn:a>"
    a, b = b"_:a", b"_:b"
    one = b'"01"^^<http://www.w3.org/2001/XMLSchema#integer>'
    also_one = b'"1"^^<http://www.w3.org/2001/XMLSchema#integer>'
    yield Example(b"SELECT * WHERE { ?x1 <urn:a> <urn:group> OPTIONAL { ?x1 <urn:b> ?x2 } }",
                  ("x1", "x2"), frozenset({(a, p, b"<urn:group>"), (b, p, b"<urn:group>"),
                                           (a, b"<urn:b>", one), (a, b"<urn:b>", also_one)}),
                  dict(rows=3, labels=2, affected=3, blank_cells=3))
    key, left, right = b"<urn:key>", b"<urn:left>", b"<urn:right>"
    yield Example(b"SELECT * WHERE { ?x1 <urn:key> <urn:r> "
                  b"OPTIONAL { ?x1 <urn:left> ?x2 . ?x1 <urn:right> ?x3 } }",
                  ("x1", "x2", "x3"),
                  frozenset({(p, key, b"<urn:r>"), (p, left, b"_:c"), (p, right, b"_:c"),
                             (key, key, b"<urn:r>"), (key, left, b"_:d")}),
                  dict(rows=2, labels=1, affected=1, blank_cells=2))
    source = b"<urn:source>"
    yield Example(b"SELECT * WHERE { ?x1 <urn:value> ?x2 OPTIONAL { ?x1 <urn:word> ?x3 } }",
                  ("x1", "x2", "x3"),
                  frozenset({(source, b"<urn:value>", value) for value in
                             (b"_:e", b"_:f", b"<urn:nonblank>")}
                            | {(source, b"<urn:word>", b'"test"@fr')}),
                  dict(rows=3, labels=2, affected=2, blank_cells=2))


def check(tool, loader, worker, root):
    cases = list(examples())
    cp = compile_worker(tool, root)
    body, graph = bootstrap(cases, root, jvm(cp, root))
    with interpreter(graph, cp, root) as ordinal:
        for i, item in enumerate(cases):
            receipt, scalar, bag = ask(ordinal, item.query)
            verified = verify(receipt, scalar, bag, set(item.variables))
            require(verified["count"] == item.expected["rows"] and verified["bag"]["status"] == "ok")
            (root / f"{i}.bag").write_bytes(bag)
    stamp = release(worker, "wdbench-ids", WORKER)
    matched = []
    with build(loader, body) as (store, provenance), ThreadPoolExecutor(max_workers=1) as pool:
        require(graph.triples == provenance["triples"])
        for i, item in enumerate(cases):
            path = root / str(i)
            packet = attempt(worker / "wdbench-ids", store, graph.triples, path, item, pool)
            result = evaluate(packet, path, item.variables, root / f"{i}.bag", item.expected["rows"])
            require(result["status"] == "match" and result["native"] == item.expected)
            matched.append(result["native"])
    require(release(worker, "wdbench-ids", WORKER) == stamp)
    return dict(graph=digest(body), triples=graph.triples, worker=stamp, loader=provenance["loader"],
                matches=matched)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("tool", "loader", "worker", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        output = check(args.tool, args.loader, args.worker, Path(temp))
    write(args.output, output)
