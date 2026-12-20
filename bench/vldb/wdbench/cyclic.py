#!/usr/bin/env python3
"""Isolate cyclic BGP operators using synthetic RDF and the embedded IDs protocol."""
import argparse
import json
import os
from pathlib import Path
import platform
import resource
import subprocess
from types import SimpleNamespace

from join_limits import canonical, digest, exercise, expected

ROOTS, LEAVES, FANOUT = 64, 256, 32
SOURCES = 8192


def suffix_graph():
    for i in range(ROOTS):
        yield f"<urn:a{i}> <urn:seed> <urn:b> ."
        for j in range(FANOUT):
            yield f"<urn:a{i}> <urn:edge> <urn:c{i}-{j}> ."
            yield f"<urn:c{i}-{j}> <urn:branch> <urn:d{i}-{j}> ."
            for hits in (0, 1, 5):
                # Every root stays visible in the last predicate, even with zero local hits.
                other = i if j < hits else (i + 1) % ROOTS
                yield f"<urn:d{i}-{j}> <urn:close{hits}> <urn:a{other}> ."
    for x in range(LEAVES):
        yield f"<urn:b> <urn:leaf> <urn:x{x}> ."
        # In the control the next binding depends on x. The first x has 64 neighbors.
        for i in (range(ROOTS) if not x else [x % ROOTS]):
            yield f"<urn:x{x}> <urn:next> <urn:u{i}> ."
    for i in range(ROOTS):
        yield f"<urn:u{i}> <urn:next> <urn:a{i}> ."


def suffix_cases(include_projection=True):
    shared = "?a <urn:seed> ?b . ?b <urn:leaf> ?x . "
    for hits, projected in ((5, "abxcd"), (1, "abxcd"), (1, "acd"), (0, "abxcd")):
        if projected == "acd" and not include_projection:
            continue
        body = shared + f"?a <urn:edge> ?c . ?c <urn:branch> ?d . ?d <urn:close{hits}> ?a"
        rows = [(f"a{i}", "b", f"x{x}", f"c{i}-{j}", f"d{i}-{j}")
                for i in range(ROOTS) for x in range(LEAVES) for j in range(hits)]
        if projected == "acd":
            rows = [(a, c, d) for a, _, _, c, d in rows]
        yield f"suffix-{hits}-{projected}", body, projected, 5, rows
    rows = [(f"a{i}", "b", f"x{x}", f"u{i}") for i in range(ROOTS)
            for x in range(LEAVES) if not x or x % ROOTS == i]
    yield "dependent-skew", shared + "?x <urn:next> ?u . ?u <urn:next> ?a", "abxu", 4, rows


def paired_graph():
    for i in range(SOURCES):
        for g in (1, 16, 128):
            yield f"<urn:x{i}> <urn:b{g}> <urn:v{g}-{i // g}> ."
        yield f"<urn:v128-{i // 128}> <urn:in> <urn:x{i}> ."
        yield f"<urn:x{i}> <urn:allow> <urn:ok> ."
        half = f"x{i}" if i % 2 == 0 else f"pad{i}"
        yield f"<urn:ok> <urn:half> <urn:{half}> ."
        for k in (1, 2, 8):
            yield f"<urn:x{i}> <urn:a{k}> <urn:u{k}-{i // k}> ."
        for z in range(1 + (i % 3 == 0)):
            yield f"<urn:u{i // 2}-{z}> <urn:two> <urn:x{i}> ."
        yield f"<urn:x{i}> <urn:hub> <urn:u{i}> ."
        yield f"<urn:x{i}> <urn:shift> <urn:u1-{(i + 1) % SOURCES}> ."
    # A single high-degree source forces a fallback. Unreachable keys
    # keep the same first attribute in the ordinary greedy order.
    for i in range(16):
        yield f"<urn:x0> <urn:hub> <urn:extra{i}> ."
    for i in range(SOURCES // 8):
        for label in ("a1", "a2", "a8", "shift"):
            yield f"<urn:noise{i}> <urn:{label}> <urn:unused> ."


def paired_cases():
    def body(left, right, g=16):
        return (f"?x <urn:allow> <urn:ok> . ?y <urn:allow> <urn:ok> . "
                f"?x <urn:{left}> ?u . ?y <urn:{right}> ?u . ?x <urn:b{g}> ?v . ?y <urn:b{g}> ?v")

    for g, k in ((1, 1), (16, 1), (128, 1), (128, 2), (128, 8)):
        # g is a multiple of k. Both attributes must agree, including x=y.
        rows = [(f"x{x}", f"x{y}", f"u{k}-{x // k}", f"v{g}-{x // g}")
                for x in range(SOURCES) for y in range(x // k * k, x // k * k + k)]
        yield f"paired-g{g}-k{k}", body(f"a{k}", f"a{k}", g), "xyuv", 4, rows

    for step in (1, 2):
        allowed = ("?x <urn:allow> <urn:ok> . ?y <urn:allow> <urn:ok>" if step == 1 else
                   "<urn:ok> <urn:half> ?x . <urn:ok> <urn:half> ?y")
        text = allowed + " . ?u <urn:two> ?x . ?u <urn:two> ?y . ?v <urn:in> ?x . ?v <urn:in> ?y"
        rows = [(f"x{x}", f"x{y}") for x in range(0, SOURCES, step)
                for y in range(x // 2 * 2, x // 2 * 2 + 2, step)
                for _ in range(1 + (x % 3 == 0 and y % 3 == 0))]
        yield f"projected-step{step}", text, "xy", 4, rows

    rows = [(f"x{x}", f"x{x}", f"u{x}", f"v16-{x // 16}") for x in range(SOURCES)]
    rows.extend(("x0", "x0", f"extra{i}", "v16-0") for i in range(16))
    yield "skewed-source", body("hub", "hub"), "xyuv", 4, rows
    rows = [(f"x{x}", f"x{x-1}", f"u1-{x}", f"v16-{x // 16}") for x in range(SOURCES) if x % 16]
    yield "asymmetric", body("a1", "shift"), "xyuv", 4, rows


def scenario(case, operation, memory_mb):
    name, body, names, width, rows = case
    if operation == "count":
        projection, names = "(COUNT(*) AS ?n)", "n"
        value = {"type": "literal", "datatype": "http://www.w3.org/2001/XMLSchema#integer", "value": str(len(rows))}
        answer = canonical(json.dumps({"head": {"vars": ["n"]}, "results": {"bindings": [{"n": value}]}}).encode(), False)
    else:
        projection = " ".join("?" + variable for variable in names)
        answer = None if len(rows) * width * 8 > memory_mb << 20 else expected(names, rows)
    query = f"SELECT {projection} WHERE {{ {body} }}".encode()
    return name, query, set(names), answer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    for name in ("builder", "baseline", "candidate"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--suite", choices=("suffix", "paired"), required=True)
    parser.add_argument("--operation", choices=("rows", "count"), default="rows")
    parser.add_argument("--threads", choices=(1, 2, 4), default=1, type=int)
    parser.add_argument("--memory-mb", choices=(1, 8), default=1, type=int)
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("provide at least one measured iteration")
    os.environ["RAYON_NUM_THREADS"] = str(args.threads)
    if args.suite == "suffix":
        graph, cases = suffix_graph(), suffix_cases(args.operation == "rows")
    else:
        graph, cases = paired_graph(), paired_cases()
    args.output.mkdir()
    source, store = args.output / "data.nt", args.output / "store"
    with source.open("x", encoding="ascii") as target:
        for count, triple in enumerate(graph, 1):
            print(triple, file=target)
    subprocess.run([args.builder, "build-disk", source, store, "--build-external"], check=True)
    controls = SimpleNamespace(store=store, cache_mb=32, timeout=20, grace=2, startup_timeout=120,
                               memory_mb=args.memory_mb, max_rows=100000, max_bytes=32 << 20, expected_triples=count)
    scenarios = [scenario(case, args.operation, args.memory_mb) for case in cases]
    binaries = {"A": args.baseline.resolve(), "B": args.candidate.resolve()}
    receipt = dict(
        dataset="synthetic", builder=digest(args.builder.read_bytes()), input_sha256=digest(source.read_bytes()),
        manifest_sha256=digest((store / "MANIFEST").read_bytes()),
        binaries={key: digest(path.read_bytes()) for key, path in binaries.items()},
        policy={k: v for k, v in vars(controls).items() if k != "store"},
        suite=args.suite, operation=args.operation, threads=args.threads, runs=args.runs,
        answers={name: answer for name, _, _, answer in scenarios},
        queries={name: digest(query) for name, query, _, _ in scenarios},
        system=platform.system(), kernel=platform.release(), machine=platform.machine(), blocks=[],
    )
    signatures = {}
    for key in "ABBA":
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        block = exercise(binaries[key], controls, scenarios, args.runs, signatures)
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        seconds = after.ru_utime - before.ru_utime + after.ru_stime - before.ru_stime
        receipt["blocks"].append(dict(binary=key, worker_cpu_s=seconds, **block))
    with (args.output / "measurements.json").open("x") as target:
        json.dump(receipt, target, indent=2)
        target.write("\n")


if __name__ == "__main__":
    main()
