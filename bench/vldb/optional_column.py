#!/usr/bin/env python3
"""Check OPTIONAL with repeated variables, sparse hits and duplicate partial rows."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from urllib.error import HTTPError

if __package__:
    from .optional import NS, PREFIX, canonical, expected, peak_kib, request, server
else:
    from optional import NS, PREFIX, canonical, expected, peak_kib, request, server


def edges(items, noise):
    for i in range(items):
        yield f"r{i}", "kind", "item"
        if i % 2:
            yield f"r{i}", "present", "yes"
    for predicate, count in (("none", 0), ("one", 1), ("three", 3), ("fan", 128)):
        for i in range(noise):
            yield f"a{i}", predicate, f"b{i}"
        for j in range(count):
            yield f"v{j}", predicate, f"v{j}"
    # Mixed role and all-three equality constraints.
    yield "fixed", "v1", "v1"
    yield "v2", "v2", "fixed"
    yield "v3", "v3", "v3"
    for i in range(128):
        yield "anchor", "fan", f"v{i}"


LEFT = "?r :kind :item ."


def cases(items):
    seeds = [f"r{i}" for i in range(items)]
    yield "bound", ["r"], LEFT + """
        OPTIONAL { ?r :present :yes }
        OPTIONAL { :fixed ?r ?r }
        OPTIONAL { ?r ?r ?r }
    """, [(r,) for r in seeds]
    for name, pattern, values in [
        ("none", "?x :none ?x", [None]),
        ("one", "?x :one ?x", ["v0"]),
        ("three", "?x :three ?x", ["v0", "v1", "v2"]),
        ("subject_predicate", "?x ?x :fixed", ["v2"]),
        ("predicate_object", ":fixed ?x ?x", ["v1"]),
        ("all_roles", "?x ?x ?x", ["v3"]),
        ("two_constants", ":anchor :fan ?x", [f"v{i}" for i in range(128)]),
        ("filter_control", "?x :three ?x FILTER (!sameTerm(?x, :v1))", ["v0", "v2"]),
    ]:
        yield name, ["r", "x"], LEFT + " OPTIONAL { " + pattern + " }", (
            (r, x) for r in seeds for x in values)
    pattern = "VALUES ?x { :v0 UNDEF :absent UNDEF } OPTIONAL { ?x :three ?x }"
    yield "mixed", ["r", "x"], LEFT + " " + pattern, (
        (r, x) for r in seeds for x in ("v0", "v0", "v1", "v2", "absent", "v0", "v1", "v2"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(args):
    build_suite(args.directory, args.binary, edges(args.items, args.noise), cases(args.items),
                items=args.items, noise=args.noise)


def build_suite(directory, binary, triples, requests, **metadata):
    directory.mkdir(parents=True)
    queries = directory / "queries"
    queries.mkdir()
    source = directory / "data.nt"
    with source.open("x") as out:
        for count, (s, p, o) in enumerate(triples, 1):
            out.write(f"<{NS}{s}> <{NS}{p}> <{NS}{o}> .\n")
    answers, checksums = {}, {}
    for name, columns, pattern, rows in requests:
        selection = " ".join(f"?{x}" for x in columns)
        path = queries / f"{name}.rq"
        path.write_text(f"{PREFIX} SELECT {selection} WHERE {{ {pattern} }}\n")
        answers[name] = expected(columns, rows)
        checksums[name] = digest(path)
    store = directory / "store"
    subprocess.run([binary, "build-disk", source, store, "--orders=4",
                    "--build-external", "--parallel-load=1"], check=True)
    oracle = dict(triples=count, sha256=digest(source), answers=answers,
                  **metadata,
                  query_sha256=checksums, manifest_sha256=digest(store / "MANIFEST"))
    (directory / "oracle.json").write_text(json.dumps(oracle, indent=2) + "\n")


def pressure(args):
    store = args.directory / "store"
    oracle = json.loads((args.directory / "oracle.json").read_text())
    if digest(store / "MANIFEST") != oracle["manifest_sha256"] or oracle["items"] < 256:
        raise ValueError("expected the prepared graph with at least 256 seeds")
    run_pressure(args, oracle, LEFT, ["?x :fan ?x", ":anchor :fan ?x"], "r x", oracle["items"] * 128)


def run_pressure(args, oracle, left, patterns, variables, rows):
    store = args.directory / "store"
    selection = " ".join("?" + v for v in variables.split())
    binaries = [("base", args.baseline), ("candidate", args.binary)]
    report = dict(oracle=oracle, stats=True, memory_mib=1,
                  rayon_threads=os.getenv("RAYON_NUM_THREADS"),
                  binaries={label: digest(path) for label, path in binaries}, samples=[])
    for pattern in patterns:
        query = f"{PREFIX} SELECT {selection} WHERE {{ {left} OPTIONAL {{ {pattern} }} }}"
        for trial in range(args.runs):
            for label, binary in binaries if trial % 2 == 0 else reversed(binaries):
                with server(binary, store, True, query_memory_mib=1) as (url, pid):
                    ready = peak_kib(pid)
                    start = time.perf_counter_ns()
                    try:
                        request(url, query)
                    except HTTPError as error:
                        if error.code != 503 or "memory" not in error.read().decode().lower():
                            raise
                    else:
                        raise RuntimeError("expected HTTP 503 for the 1 MiB expansion")
                    elapsed = (time.perf_counter_ns() - start) / 1e6
                    peak = peak_kib(pid)
                    follow_up = canonical(request(url, f"{PREFIX} SELECT ?k WHERE {{ :r0 :kind ?k }}"), False)
                    if follow_up != expected(["k"], [("item",)]):
                        raise RuntimeError("incorrect answer after refusal")
                    report["samples"].append(dict(label=label, trial=trial, pattern=pattern,
                        status=503, expected_rows=rows, follow_up=follow_up,
                        query_sha256=hashlib.sha256(query.encode()).hexdigest(),
                        refusal_ms=elapsed, ready_peak_kib=ready, refusal_peak_kib=peak))
    args.report.write_text(json.dumps(report, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("prepare")
    make.add_argument("--items", type=int, default=256)
    make.add_argument("--noise", type=int, default=4096)
    test = sub.add_parser("pressure")
    test.add_argument("report", type=Path)
    test.add_argument("--baseline", type=Path, required=True)
    test.add_argument("--runs", type=int, default=6)
    for cmd in [make, test]:
        cmd.add_argument("--binary", type=Path, required=True)
    make.add_argument("directory", type=Path)
    test.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        if args.items < 1 or args.noise < 0:
            parser.error("need at least one seed and nonnegative noise")
        prepare(args)
    else:
        if args.runs < 1:
            parser.error("need at least one trial")
        pressure(args)


if __name__ == "__main__":
    main()
