"""Verify every syntactic operator, required token and OPTIONAL boundary with Apache ARQ."""
import argparse
import json
from pathlib import Path

from ..cardinality import java, plan
from . import grammar
from audit_pack import require
from factor_scope import parse, pinned
from prepare import digest

CHECKER = Path(__file__).with_name("ShapeWitness.java")
SIGNS = {"star": b"*", "maybe": b"?", "plus": b"+", "inverse": b"^", "either": b"|", "sequence": b"/"}


def emit(expr):
    if expr[0] == "label":
        return expr[1]
    if expr[0] == "unknown":
        return b"!"
    return b" ".join([SIGNS[expr[0]], *map(emit, expr[1:])])


def direct(atoms, groups):
    for atom in atoms:
        yield b" ".join(atom) + b"\n"
    for child in groups:
        yield b"{\n"
        yield from direct(*child)
        yield b"}\n"


def encode(case):
    if case.category in ("paths", "c2rpqs"):
        pattern = case.query.removeprefix(b"SELECT * WHERE { ").removesuffix(b" }")
        result = []
        for left, tokens, right in grammar.path_tokens(pattern):
            route = tokens[0] if len(tokens) == 1 else emit(grammar.syntax(tokens))
            result.append(b" ".join((left, route, right)) + b"\n")
        return b"".join(result)
    return b"".join(direct(*parse(case.query)))


def run(root, tool, directory):
    directory.mkdir()
    data = {q.key: q for q in pinned(root)}
    require(tuple(data) == grammar.ORDER, "different corpus")
    runtime = java.compile_java(tool, directory)
    java.execute(directory, "reader", ["javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC",
                                      "--release", "17", "-cp", runtime[-1], "-d", directory / "classes", CHECKER])
    expected = "".join(digest(encode(q)) + "\n" for q in data.values()).encode()
    payload = plan.payload(data, grammar.ORDER)
    raw = java.execute(directory, "syntax", [*runtime, "ShapeWitness"], payload)
    require(raw == expected, "syntax reader disagreement")
    return dict(cases=len(data), syntax_sha256=digest(raw), input_sha256=digest(payload),
                reader_sha256=digest(CHECKER.read_bytes()), dependency=java.PIN)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("source", type=Path)
    args.add_argument("tool", type=Path)
    args.add_argument("scratch", type=Path)
    options = args.parse_args()
    print(json.dumps(run(options.source, options.tool, options.scratch), sort_keys=True, indent=2))
