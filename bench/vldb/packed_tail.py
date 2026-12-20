#!/usr/bin/env python3
"""Reproduce the controlled tail-join ablation on a deterministic RDF graph.

'prepare' writes a fresh graph, SPARQL suite and independent typed answer
digests. Build that graph once per storage layout. 'bench' keeps the exact
base fixed across query modes, uses the same executable for every ablation,
and separately reports a fresh main executable when supplied.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import statistics
import time

import modes
from run_queries import canonical, load_queries

ARMS = ("off", "decoded", "stream", "reuse", "full")
NS = "urn:tail:"


def node(i):
    return f"{NS}x{i:012d}"


def graph(n):
    for i in range(n):
        x = node(i)
        for predicate in ["all", "dense", "even" if i % 2 == 0 else "odd"]:
            yield x, predicate, NS + "yes"
        for predicate, stride in [("third", 3), ("skew", 23), ("sparse", 47)]:
            if i % stride == 0:
                yield x, predicate, NS + "yes"
        if i < 37:
            yield x, "tiny", NS + "yes"
        if (i * 104729 + 13) % 131 < 63:
            yield x, "holes", NS + "yes"
        if i % 5 == 0:
            yield NS + "origin", "reverse", x
        yield x, "leaf", NS + "first"
        if i % 4 == 0:
            yield x, "leaf", NS + "second"


def answers(n):
    def count(value):
        row = {"n": {"type": "literal", "datatype": "http://www.w3.org/2001/XMLSchema#integer",
                     "value": str(value)}}
        return canonical(json.dumps({"head": {"vars": ["n"]}, "results": {"bindings": [row]}}), False)

    # Arithmetic oracle for the generated instance. Each x satisfying
    # both even and third is a multiple of 6. Its leaf has multiplicity
    # two precisely on multiples of 12. Repeating the same ground predicate filter does not square its cardinality.
    def multiples(k):
        return (n - 1) // k + 1

    def rows(bag):
        h = hashlib.sha256(json.dumps(["x"]).encode())
        length = 0
        for i in range(0, n, 6):
            copies = 1 + int(bag and i % 12 == 0)
            row = [{"type": "uri", "value": node(i)}]
            h.update((b"\n" + json.dumps(row, sort_keys=True, separators=(",", ":")).encode()) * copies)
            length += copies
        return [length, h.hexdigest()]

    total = multiples(6) + multiples(12)
    holes = sum((i * 104729 + 13) % 131 < 63 for i in range(0, n, 2))
    return {
        "01-dense": count(n),
        "02-holes": count(holes),
        "03-strided": count(multiples(6)),
        "04-disjoint": count(0),
        "05-three": count(multiples(30)),
        "06-repeated": count(multiples(2)),
        "07-leaf": count(total),
        "08-hidden": count(total),
        "09-distinct-count": count(multiples(6)),
        "10-emit": rows(False),
        "11-bag": rows(True),
        "12-distinct": rows(False),
        "13-sparse": count(multiples(47)),
        "14-skew": count(multiples(23)),
        "15-tiny": count(19),
    }


def queries():
    def query(names, select="(COUNT(*) AS ?n)", leaf=None):
        patterns = [":origin :reverse ?x" if p == "reverse" else f"?x :{p} :yes" for p in names.split()]
        if leaf:
            patterns.append(f"?x :leaf {leaf}")
        body = " . ".join(patterns)
        return f"PREFIX : <{NS}>\nSELECT {select} WHERE {{ {body} }}\n"

    return {
        "01-dense": query("all dense"),
        "02-holes": query("even holes"),
        "03-strided": query("even third"),
        "04-disjoint": query("even odd"),
        "05-three": query("even third reverse"),
        "06-repeated": query("even even"),
        "07-leaf": query("even third", leaf="?y"),
        "08-hidden": query("even third", leaf="[]"),
        "09-distinct-count": query("even third", "(COUNT(DISTINCT ?x) AS ?n)", "?y"),
        "10-emit": query("even third", "?x"),
        "11-bag": query("even third", "?x", "?y"),
        "12-distinct": query("even third", "DISTINCT ?x", "?y"),
        "13-sparse": query("all sparse"),
        "14-skew": query("all skew"),
        "15-tiny": query("even tiny"),
    }


def prepare(root, n):
    suite = root / "queries"
    suite.mkdir(parents=True)
    triples = 0
    with (root / "input.nt").open("x") as out:
        for s, p, o in graph(n):
            out.write(f"<{s}> <{NS}{p}> <{o}> .\n")
            triples += 1
    for name, text in queries().items():
        (suite / f"{name}.rq").write_text(text)
    info = dict(items=n, triples=triples, answers=answers(n))
    (root / "expected.json").write_text(json.dumps(info, indent=2) + "\n")
    print(n, "centers", triples, "triples")


@contextmanager
def setting(arm):
    saved = os.environ.copy()
    try:
        os.environ.pop("TL_PACKED_TRACE", None)
        os.environ.pop("TL_PACKED_TAIL", None)
        if arm in ARMS[1:]:
            os.environ["TL_PACKED_TAIL"] = arm
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


def bench(args):
    info = json.loads((args.directory / "expected.json").read_text())
    suite = load_queries(str(args.directory / "queries"))
    if dict(suite) != queries() or info["answers"] != answers(info["items"]):
        raise ValueError("suite or reference answers changed")
    binary = {"candidate": args.release.resolve()}
    arms = list(args.arms)
    if args.baseline:
        binary["main"] = args.baseline.resolve()
        arms.insert(0, "main")
    names = sorted({"triplelight" if m == "http" else "examples/embedded_bench" for m in args.modes})
    boot = Path("/proc/sys/kernel/random/boot_id")
    stamp = boot.read_text().strip() if boot.exists() else None
    report = dict(
        timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        kernel=platform.release(), host=platform.machine(), boot=stamp,
        binaries={k: {n: modes.sha256(path / n) for n in names} for k, path in binary.items()},
        manifest_sha256=modes.sha256(args.store / "MANIFEST"),
        query_sha256={k: hashlib.sha256(q.encode()).hexdigest() for k, q in suite},
        stats=True, cache_mib=6144, rayon_threads=os.environ.get("RAYON_NUM_THREADS"),
        reference=info, attempts=[],
    )
    args.output.touch(exist_ok=False)

    def save():
        args.output.write_text(json.dumps(report, indent=2) + "\n")

    failures = 0
    for mode in args.modes:
        for turn in range(args.passes):
            for arm in arms[::1 if turn % 2 == 0 else -1]:
                attempt = dict(mode=mode, turn=turn, arm=arm, success=False)
                report["attempts"].append(attempt)
                save()
                print(mode, turn, arm, flush=True)
                release = binary["main" if arm == "main" else "candidate"]
                try:
                    if stamp and boot.read_text().strip() != stamp:
                        raise RuntimeError("boot changed")
                    with setting(arm):
                        result = modes.measure(release, args.store, mode, suite, args.runs)
                    attempt["queries"] = result
                    actual = {k: r["rows_sha256"] for k, r in result.items()}
                    if actual != info["answers"]:
                        raise ValueError(f"answer mismatch {sorted(k for k in info['answers'] if actual.get(k) != info['answers'][k])}")
                    attempt["success"] = True
                except Exception as err:
                    failures += 1
                    attempt["failure"] = f"{type(err).__name__} in {mode}/{turn}/{arm}"
                    print(err, flush=True)
                save()
        for name, _ in suite:
            values = []
            for arm in arms:
                samples = [a["queries"][name]["median_ms"] for a in report["attempts"]
                           if a["success"] and a["mode"] == mode and a["arm"] == arm]
                values.append(f"{arm}={statistics.median(samples):.4f}" if len(samples) == args.passes else f"{arm}=failed")
            print(mode, name, *values, flush=True)
    if failures:
        raise SystemExit(f"{failures} failed attempts")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("prepare")
    make.add_argument("directory", type=Path)
    make.add_argument("--items", type=int, default=131072)
    run = sub.add_parser("bench")
    run.add_argument("directory", type=Path)
    run.add_argument("store", type=Path)
    run.add_argument("output", type=Path)
    run.add_argument("--release", type=Path, required=True)
    run.add_argument("--baseline", type=Path)
    run.add_argument("--arms", nargs="+", choices=ARMS, default=ARMS)
    run.add_argument("--modes", nargs="+", choices=("http", "owned", "ids"), default=["http", "owned", "ids"])
    run.add_argument("--runs", type=int, default=7)
    run.add_argument("--passes", type=int, default=2)
    args = parser.parse_args()
    if args.command == "prepare":
        if not 32768 <= args.items <= 10**12:
            parser.error("need 32768 to 10^12 centers")
        prepare(args.directory, args.items)
    else:
        if min(args.runs, args.passes) < 1 or len(set(args.modes)) != len(args.modes) or len(set(args.arms)) != len(args.arms):
            parser.error("need distinct modes and arms and positive runs and passes")
        if not (args.store / "MANIFEST").is_file() or (args.store / "CURRENT").exists():
            parser.error("use an immutable build-disk base")
        bench(args)


if __name__ == "__main__":
    main()
