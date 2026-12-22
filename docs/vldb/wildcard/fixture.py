"""Verify each subject probe and the full bag interval on a tiny generated HDT."""

import argparse
from pathlib import Path

from . import capture, model, packet
from .oracle import A, B, C, DECOY, K, M, P, Q, R, W, X, Y, Z, document, examples, matches
from ..cardinality import java
from factor_diagnostic import encoded, write
from factor_scope import digest, require

GRAPH = {(A, K, C), (B, K, C), (A, P, A), (A, P, B), (A, Q, A), (A, Q, B), (C, Q, A),
         (A, R, A), (A, R, B), (B, R, C)}


def controls():
    yield from examples()
    a, b = b"?x5", b"?x6"
    direct = [(X, K, C)]
    yield "two_equal", document(direct, [(X, P, Y), (X, P, Z), (Y, Q, W), (Z, Q, M)])
    yield "three", document(direct, [(X, P, Y), (X, R, Z), (Y, Q, W), (Z, Q, M), (X, Q, a), (a, P, b)])
    yield "gap", document(direct, [(X, P, Y), (Y, DECOY, Z), (Z, Q, W)])
    yield "zero", document([(X, DECOY, C)], [(X, P, Y), (Y, Q, Z)])


def run(tool, private):
    private.mkdir(mode=0o700)
    questions = dict(controls())
    eligible = [(name, model.recognize(case)) for name, case in questions.items()]
    require(len(eligible) == 12 and all(s is not None for _, s in eligible))
    probes = packet.assemble(eligible, [], {})
    nt = private / "fixture.nt"
    nt.write_bytes(b"".join(b" ".join(t) + b" .\n" for t in sorted(GRAPH)))
    hdt = private / "fixture.hdt"
    runtime = java.compile_java(tool, private)
    java.execute(private, "tiny", [*runtime, "TinyHdt", nt, hdt])
    raw = java.execute(private, "scan", [*runtime, "HdtSizes", hdt, str(len(GRAPH)), "fixture"],
                       probes.payload())
    graph, rows = java.unpack(raw, len(probes.queries), "scan")
    require(graph["triples"] == len(GRAPH))
    shape = capture.verify_shapes(probes, rows)
    actual = [r["rows"] for r in rows]
    independent = [len(matches(text, GRAPH)) for text in probes.queries]
    require(actual == independent)
    checked = probes.checked(actual)
    summary = {}
    for name, query in questions.items():
        bounds = checked[name]
        n = len(matches(query, GRAPH))
        require(bounds["lower"] <= n <= bounds["upper"])
        summary[name] = dict(bounds, exact=n)
    return dict(graph=graph, shapes=shape, verified=len(actual), calls=digest(encoded(actual)),
                records=summary, dependency=java.PIN, raw=digest(raw))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("tool", "private", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, run(args.tool, args.private))
