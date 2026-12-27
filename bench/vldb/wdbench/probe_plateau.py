#!/usr/bin/env python3
"""Exercise finite CRJ dispatch and typed SPARQL bags on both disk interfaces."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paired_subset
from dispatch import PLATEAUS
from run import unique_object
from plateau.oracle import EDGES, controls, primary, replay

CASES = {(c.name.removesuffix("-inverse"), c.inverse): c for c in (*primary(), *controls())}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def graph():
    # Preserve first occurrence order for builders that assign IDs on insertion.
    for s, t in EDGES:
        yield f"<urn:n{s:02}> <urn:p> <urn:n{t:02}> .\n"


def cases():
    for (shape, inverse), case in CASES.items():
        expected = Counter((f"urn:n{s:02}", f"urn:n{t:02}") for s, t in case.truth())
        yield shape, inverse, case.request().encode(), expected


def answer(payload):
    data = json.loads(payload, object_pairs_hook=unique_object)
    require(isinstance(data["results"]["bindings"], list), "expected a list of bindings")
    require(data["head"]["vars"] == ["s", "t"], "unexpected projection")
    result = Counter()
    for row in data["results"]["bindings"]:
        require(row.keys() == {"s", "t"} and all(
            value.keys() == {"type", "value"} and value["type"] == "uri"
            and type(value["value"]) is str for value in row.values()), "expected two typed IRIs")
        result[row["s"]["value"], row["t"]["value"]] += 1
    return result


def inspect(capture, strategy, shape, inverse):
    trace = capture.finish("baseline", strategy)
    require(isinstance(trace, dict) and "error" in trace and trace["error"] is None, "incomplete trace")
    batches = trace.get("batches")
    require(isinstance(batches, list) and len(batches) == 1 and isinstance(batches[0], dict),
            "expected exactly one CRJ batch")
    batch = batches[0]
    case = CASES[shape, inverse]
    tariff, permission = strategy.split("-")
    totals = replay(case, tariff, permission == "meeting")["total"]
    expected = dict(strategy=strategy, eligible=True, reason="eligible", fallback=False,
                    plus=not case.star, inverse=inverse, **totals)
    for key, value in expected.items():
        require(type(batch.get(key)) is type(value) and batch[key] == value,
                f"{strategy} {shape} inverse={inverse} wrong or missing {key}")


def exercise(base, count, mode, binary, strategy, trace):
    argv = [str(base), str(base), str(base), "--case-list", "bindings", "--" + mode, str(binary),
            "--crj", strategy, "--cache-mb", "64"]
    args = paired_subset.parser().parse_args(argv)
    args.anchor = args.cgroup = None
    args.trace_plan = trace
    args.expected_triples = count
    args.timing = not trace
    with paired_subset.connect(mode, binary, args) as (worker, capture):
        require((capture is not None) == trace, "unexpected capture state")
        for shape, inverse, query, expected in cases():
            if trace:
                capture.begin()
            record, payload = worker.ask(query)
            require(record["status"] == "ok" and type(record["start"]) is int and record["start"] == 1,
                    f"failed or restarted worker for {mode} {shape}")
            if mode == "ids":
                require(type(record.get("id_rows")) is int and record["id_rows"] == sum(expected.values()),
                        f"wrong ID cardinality for {strategy} {shape} {inverse}")
            require(answer(payload) == expected, f"wrong bag for {mode} {strategy} {shape} {inverse}")
            if trace:
                inspect(capture, strategy, shape, inverse)
            print(mode, strategy, int(trace), shape, int(inverse), sum(expected.values()), flush=True)


def jena(classpath, source, checks):
    query = source.with_suffix(".rq")
    for shape, inverse, text, expected in checks:
        query.write_bytes(text)
        response = subprocess.check_output(["java", "-cp", classpath, "arq.query",
                                            "--data", str(source), "--query", str(query),
                                            "--results=JSON"], timeout=60)
        require(answer(response) == expected, f"wrong Jena bag for {shape} inverse={inverse}")
        print("jena", shape, int(inverse), sum(expected.values()), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("triplelight", type=Path)
    parser.add_argument("ids", type=Path)
    parser.add_argument("--jena-classpath", help="also verify generated answers with Apache Jena ARQ")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="plateau-crj-") as tmp:
        root = Path(tmp)
        source, base = root / "graph.nt", root / "base"
        triples = list(graph())
        source.write_text("".join(triples), encoding="utf-8")
        if args.jena_classpath:
            jena(args.jena_classpath, source, cases())
        subprocess.run([args.triplelight.resolve(), "build-disk", source, base], check=True)
        for mode, binary in (("ids", args.ids), ("http", args.triplelight)):
            for strategy in PLATEAUS:
                for trace in (True, False):
                    exercise(base, len(triples), mode, binary.resolve(), strategy, trace)


if __name__ == "__main__":
    main()
