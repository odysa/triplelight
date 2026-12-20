#!/usr/bin/env python3
"""Synthetic full-answer controls for fixed-endpoint path membership."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import subprocess

if __package__:
    from .run_queries import canonical
else:
    from run_queries import canonical


NS = "urn:reach:"


def graph(items, depth, fan_in):
    edges = set()

    def seed(item, start, kind="entry"):
        edges.add((item, "kind", kind))
        edges.add((item, "start", start))

    for i in range(items):
        start = f"a{i}"
        seed(f"r{i}", start)
        if i % 7 == 0:
            seed(f"r{i}", f"a{(i + 3) % items}")
        seed(f"copy{i}", "h0", "same")
        edges.add((start, "route", "d0" if i % 3 else "h0"))
        edges.add((start, "local", f"l{i}"))
        edges.add((start, "quick", "goal"))
        edges.add((start, "dense", f"g{i % 16}"))
    for x in ("goal", "h7", "h9", "d3", "d0", "m0", "m1", "m2", "u0", "u1"):
        seed(f"other{x}", x)
    for i in range(depth):
        edges.add((f"h{i}", "route", f"h{i+1}" if i+1 < depth else "goal"))
        edges.add((f"d{i}", "route", f"d{(i+1) % depth}"))
    for a, b in (("m0", "m1"), ("m1", "m0"), ("m0", "goal"), ("m0", "m2"),
                 ("m2", "d0"), ("u0", "u1"), ("u0", "goal")):
        edges.add((a, "route", b))
    for i in range(16):
        for j in range(16):
            edges.add((f"g{i}", "dense", f"g{j}"))
    for i in range(fan_in):
        for p in ("route", "dense", "local"):
            edges.add((f"noise{i}", p, "goal"))
        edges.add((f"noise{i}", "wide", "zz"))
        for x in ("hit", "miss"):
            edges.add((x, "wide", f"leaf{i}"))
    edges.add(("hit", "wide", "zz"))
    for i in range(8):
        edges.add((f"l{i}", "local", "goal"))
    return edges


def reaches(edges, predicate, target, zero):
    """Plain reverse traversal from scratch, with no sharing across queries."""
    incoming = defaultdict(list)
    for x, p, y in edges:
        if p == predicate:
            incoming[y].append(x)
    seen = {target} if zero else set()
    pending = [target]
    while pending:
        for x in incoming[pending.pop()]:
            if x not in seen:
                seen.add(x)
                pending.append(x)
    return seen


def iri(x):
    return {"type": "uri", "value": NS + x}


def cases(edges):
    for name, source, predicate, target in [
        ("single_dense", "g0", "dense", "goal"),
        ("single_direct", "hit", "wide", "zz"),
        ("single_miss", "miss", "wide", "zz"),
    ]:
        body = f"VALUES ?x {{ :{source} }} ?x :{predicate}+ :{target}"
        query = f"PREFIX : <{NS}> SELECT * WHERE {{ {body} }}\n"
        rows = [{"x": iri(source)}] if source in reaches(edges, predicate, target, False) else []
        yield name, query, {"head": {"vars": ["x"]}, "results": {"bindings": rows}}

    for name in ("route", "star", "inverse", "reversed", "sequence", "edge", "missing",
                 "dense", "local", "quick", "repeated"):
        kind = "same" if name == "repeated" else "entry"
        pred = name if name in ("dense", "quick", "local") else "route"
        target = "absent" if name == "missing" else "goal"
        zero = name == "star"
        hidden = name in ("sequence", "edge")
        suffix = f":{pred}{'*' if zero else '+'} :{target}"
        if hidden:
            source = "?item" if name == "edge" else "?item :kind :entry ;"
            body = f"{source} :start/{suffix}"
        else:
            path = {"inverse": ":goal (^:route)+ ?x",
                    "reversed": ":goal ^(:route+) ?x"}.get(name, f"?x {suffix}")
            body = f"?item :kind :{kind} ; :start ?x . {path}"
        reached = reaches(edges, pred, target, zero)
        rows = []
        for item, p, x in edges:
            if p == "start" and x in reached and (name == "edge" or (item, "kind", kind) in edges):
                row = {"item": iri(item)}
                if not hidden:
                    row["x"] = iri(x)
                rows.append(row)
        columns = ["item"] if hidden else ["item", "x"]
        query = f"PREFIX : <{NS}> SELECT * WHERE {{ {body} }}\n"
        yield name, query, {"head": {"vars": columns}, "results": {"bindings": rows}}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare_store(out, binary, edges, workload, **parameters):
    out.mkdir(parents=True)
    queries = out / "queries"
    queries.mkdir()
    source = out / "data.nt"
    with source.open("w") as f:
        for triple in sorted(edges):
            f.write(" ".join(f"<{NS}{v}>" for v in triple) + " .\n")
    answers, checksums = {}, {}
    for name, query, result in workload:
        path = queries / f"{name}.rq"
        path.write_text(query)
        answers[name] = canonical(json.dumps(result), False)
        checksums[name] = digest(path)
    store = out / "store"
    subprocess.run([binary, "build-disk", source, store, "--orders=4",
                    "--build-external", "--parallel-load=1"], check=True)
    oracle = dict(triples=len(edges), sha256=digest(source), answers=answers,
                  query_sha256=checksums, manifest_sha256=digest(store / "MANIFEST"), **parameters)
    (out / "oracle.json").write_text(json.dumps(oracle, indent=2) + "\n")


def verify(oracle, report):
    for field in ("manifest_sha256", "query_sha256"):
        if report[field] != oracle[field]:
            raise RuntimeError(f"wrong input: {field}")
    actual = {name: result["answer"] for name, result in report["queries"].items()}
    if actual != oracle["answers"]:
        raise RuntimeError("missing query or incorrect typed bag")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("prepare")
    make.add_argument("directory", type=Path)
    make.add_argument("--binary", type=Path, required=True)
    make.add_argument("--items", type=int, default=128)
    make.add_argument("--depth", type=int, default=96)
    make.add_argument("--fan-in", type=int, default=192)
    check = sub.add_parser("verify")
    check.add_argument("directory", type=Path)
    check.add_argument("report", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        if args.items < 8 or args.depth < 10 or args.fan_in < 0:
            parser.error("need at least 8 items, depth 10 and nonnegative fan-in")
        edges = graph(args.items, args.depth, args.fan_in)
        prepare_store(args.directory, args.binary, edges, cases(edges),
                      items=args.items, depth=args.depth, fan_in=args.fan_in)
    else:
        oracle = json.loads((args.directory / "oracle.json").read_text())
        verify(oracle, json.loads(args.report.read_text()))
        print(f"{len(oracle['answers'])} typed bags match")


if __name__ == "__main__":
    main()
