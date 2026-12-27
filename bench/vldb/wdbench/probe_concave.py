#!/usr/bin/env python3
"""Exercise the opt-in clock on native disk workers with and without diagnostics."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paired_subset
from dispatch import CONCAVE


def require(value, message):
    if not value:
        raise ValueError(message)


def graph():
    edges = [(f"s{i}", "hub") for i in range(4)]
    edges.extend(("hub", f"leaf{i}") for i in range(20))
    edges.extend((f"other{i}", "target") for i in range(351))
    edges.extend([("a", "b"), ("b", "a"), ("b", "c")])
    for a, b in edges:
        yield f"<urn:{a}> <urn:p> <urn:{b}> .\n"
        yield f"<urn:{b}> <urn:q> <urn:{a}> .\n"


def cases():
    fan = " ".join(f"(:s{i} :target :t{i})" for i in (0, 1, 2, 3, 0, 3))
    mixed = "(:a :a :aa) (:a :c :ac) (:c :a :ca) (:a :c :ac) (:c :c :cc)"
    for path, inverse in ((":p", False), ("(^:q)", True)):
        for shape, bindings, op, expected in [
            ("fan", fan, "+", {}),
            ("cycle", mixed, "+", {"aa": 1, "ac": 2}),
            ("nullable", mixed, "*", {"aa": 1, "ac": 2, "cc": 1}),
        ]:
            query = (f"PREFIX : <urn:> SELECT ?tag WHERE {{ VALUES (?x ?y ?tag) {{ {bindings} }}"
                     f" ?x {path}{op} ?y }}")
            yield shape, inverse, query.encode(), Counter({"urn:" + k: v for k, v in expected.items()})


def answer(payload):
    data = json.loads(payload)
    require(data["head"]["vars"] == ["tag"], "unexpected projection")
    result = Counter()
    for row in data["results"]["bindings"]:
        require(row.keys() == {"tag"} and row["tag"].keys() == {"type", "value"}
                and row["tag"]["type"] == "uri", "expected a single typed IRI")
        result[row["tag"]["value"]] += 1
    return result


def inspect(capture, strategy, shape, inverse):
    trace = capture.finish("baseline", strategy)
    require(trace["error"] is None, f"incomplete trace {trace['error']}")
    batch, = trace["batches"]
    require(batch["reason"] == "eligible" and batch["inverse"] == inverse
            and batch["plus"] == (shape != "nullable"), f"unexpected route {batch}")
    if shape == "fan":
        # Four roots each deliver 43 replies. Only two positions per
        # root are private. The other 41 activate on their second reuse.
        expected = dict(rows=6, pairs=4, sources=4, targets=1, events=262, items=139, edges=174,
                        ties=88, free_rounds=41, bid_activations=41, bid_steps=174, bid_ticks=5_898_240)
        require(all(batch[k] == v for k, v in expected.items()), f"unexpected fan ledger {batch}")


def exercise(base, count, mode, binary, strategy, trace):
    argv = [str(base), str(base), str(base), "--case-list", "bindings", "--" + mode, str(binary),
            "--crj", strategy, "--cache-mb", "64"]
    args = paired_subset.parser().parse_args(argv)
    args.anchor = args.cgroup = None
    args.trace_plan = trace
    args.expected_triples = count
    args.timing = not trace
    with paired_subset.connect(mode, binary, args) as (worker, capture):
        for shape, inverse, query, expected in cases():
            if capture:
                capture.begin()
            record, payload = worker.ask(query)
            require(record["status"] == "ok" and record["start"] == 1, f"{mode} {shape} {record['status']}")
            require(answer(payload) == expected, f"wrong bag for {mode} {strategy} {shape} {inverse}")
            if capture:
                inspect(capture, strategy, shape, inverse)
            print(mode, strategy, int(trace), shape, int(inverse), sum(expected.values()), flush=True)


def jena(classpath, source):
    """Grade the same bags without going through either TripleLight interface."""
    query = source.with_suffix(".rq")
    for shape, inverse, text, expected in cases():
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
    with TemporaryDirectory(prefix="concave-crj-") as tmp:
        root = Path(tmp)
        source, base = root/"graph.nt", root/"base"
        triples = list(graph())
        source.write_text("".join(triples), encoding="utf-8")
        if args.jena_classpath:
            jena(args.jena_classpath, source)
        subprocess.run([args.triplelight.resolve(), "build-disk", source, base], check=True)
        for mode, binary in (("ids", args.ids), ("http", args.triplelight)):
            for strategy in CONCAVE:
                for trace in (True, False):
                    exercise(base, len(triples), mode, binary.resolve(), strategy, trace)


if __name__ == "__main__":
    main()
