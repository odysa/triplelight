"""Small public counterexamples to weakened premises. Evaluate whole SELECT bags on two engines."""
import argparse
import json
import os
from pathlib import Path
import subprocess

from ..cardinality import volume_arq
from ..cardinality.volume_packet import typed
from audit_pack import require
from prepare import digest

A, B, C, D, E, P, Q, R, U = [f"<urn:boundary:{x}>" for x in "abcdepqru"]
X, Y, Z, L = "?x0", "?x1", "?x2", "?x3"


def select(body):
    return "SELECT * WHERE { " + body + " }"


def examples():
    # The proposed source size must never exceed the target in a valid transfer.
    graph = [(A, P, B), (A, P, C), (A, Q, D)]
    yield "lost-witness", graph, select(f"{X} {P} {Y} . {X} {Q} {D}"), select(f"{X} {Q} {D}"), 2, 1
    body = f"{X} {P} {Y}"
    yield "distinct", graph, select(body), f"SELECT DISTINCT {X} WHERE {{ {body} }}", 2, 1
    yield "plain-projection", graph, select(body), f"SELECT {X} WHERE {{ {body} }}", 2, 2
    required = f"{A} {Q} {X}"
    later = f"{A} {P} {Y}"
    hit = f"{required} OPTIONAL {{ {A} {Q} {Y} }} OPTIONAL {{ {later} }}"
    yield "skipped-arm", graph, select(f"{required} . {later}"), select(hit), 2, 1
    db = [(A, R, C), (B, P, D), (B, P, E), (E, Q, D)]
    hit = f"{X} {R} {C} OPTIONAL {{ {B} {P} {Y} OPTIONAL {{ {X} {Q} {D} }} }}"
    yield "nested-conflict", db, select(f"{X} {R} {C} . {B} {P} {Y}"), select(hit), 2, 1
    db = [(A, R, C), (B, P, D), (B, P, E), (D, Q, A), (E, Q, B)]
    hit = f"{A} {R} {X} OPTIONAL {{ {D} {Q} {Z} }} OPTIONAL {{ {B} {P} {Y} OPTIONAL {{ {E} {Q} {Z} }} }}"
    yield "two-omissions", db, select(f"{A} {R} {X} . {B} {P} {Y}"), select(hit), 2, 1
    one = [(A, P, B)]
    yield "variable-reuse", one, select(f"{X} {P} {Y}"), select(f"{X} {P} {X}"), 1, 0
    yield "edge-direction", one, select(f"{A} {P} {Y}"), select(f"{Y} {P} {A}"), 1, 0
    yield "predicate-name", one, select(f"{X} {P} {Y}"), select(f"{X} {Q} {Y}"), 1, 0
    alt = "<urn:other:b>"
    yield "term-local-name", one, select(f"{X} {P} {B}"), select(f"{X} {P} {alt}"), 1, 0
    suffix = "^^<http://www.w3.org/2001/XMLSchema#integer>"
    first, second = '"1"' + suffix, '"01"' + suffix
    yield "term-lexical", [(A, P, first)], select(f"{X} {P} {first}"), select(f"{X} {P} {second}"), 1, 0
    yield "union-tag", one, select(f"{X} ({P}|{P}) {Y}"), select(f"{X} {P} {Y}"), 2, 1
    yield "optional-identity", one, select(f"{A} {P}? {X}"), select(f"{A} {P}+ {X}"), 2, 1
    yield "inactive", [], select(f"{U} {P}* {X}"), select(f"{X} {P}* {X}"), 1, 0
    yield "predicate-only", one, select(f"{X} {L} {Y}"), select(f"{X} {L} {Y} . {L} {Q}* {L}"), 1, 0
    db = [(A, P, B), (A, P, C), (B, Q, D), (C, Q, D), (D, R, E)]
    yield "hidden-sequence", db, select(f"{A} {P}/{Q} {X} . {X} {R} {E}"), select(f"{X} {R} {E}"), 2, 1
    # Show a mistaken sum or product using ordinary UNION or two disjoint variable names.
    left = f"{A} {P} {Y}"
    right = f"{X} {P} {B}"
    yield "different-partitions", one, select(f"{{ {left} }} UNION {{ {right} }}"), select(f"{X} {P} {Y}"), 2, 1
    db = [(A, P, C), (B, Q, D)]
    yield "dependent-product", db, select(f"{X} {P} {C} . {Y} {Q} {D}"), select(f"{X} {P} {C} . {X} {Q} {D}"), 1, 0


def native(binary, graph, query):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TRIPLELIGHT_", "TL_"))}
    env["RAYON_NUM_THREADS"] = "1"
    cmd = [binary, ":memory:"]
    if graph.stat().st_size:
        cmd.extend(["-cmd", f".import {graph.name}"])
    try:
        result = subprocess.run([*cmd, "-json", "-batch", "-c", query], cwd=graph.parent, env=env,
                                capture_output=True, check=True, timeout=15)
    except subprocess.SubprocessError as exc:
        return type(exc).__name__, None, None
    return "ok", result.stdout, None


def replay(binary, tool, directory):
    directory.mkdir()
    runtime = volume_arq.compile_memory(tool, directory)
    runs = {}
    for label, graph, a, b, x, y in examples():
        path = directory / f"{label}.nt"
        path.write_text("".join(" ".join(row) + " .\n" for row in graph))
        entry = dict(graph=graph, queries=[a, b], expected=[x, y])
        methods = dict(arq=volume_arq.ask(directory, label, runtime, path, len(graph), [a, b], model=True),
                       native=(native(binary, path, text) for text in (a, b)))
        for name, replies in methods.items():
            actual = []
            for status, body, _ in replies:
                actual.append(dict(status=status, typed=typed(body, False) if body else None))
            require(len(actual) == 2, "missing mutation reply")
            entry[name] = actual
        runs[label] = entry
    return dict(native_sha256=digest(binary.read_bytes()), arq="4.3.2", dependency=volume_arq.java.PIN, cases=runs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("binary", "tool", "scratch"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(args.binary.resolve(), args.tool, args.scratch), sort_keys=True, indent=2))
