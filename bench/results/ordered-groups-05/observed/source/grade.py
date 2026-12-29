"""Verify the exact ordered typed rows of a sealed ARQ replay or bare answer directory."""

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixtures import sha
from truth import Graph, answer, commitment, encoded, parse, require as need

PIN = "cd4b33088add815a341a64fb9bffa75bdb651717cc96510760312ecb21dab8cd"
ERRORS = (OSError, ValueError, TypeError, RecursionError, OverflowError)


def read(path, cap=16 << 20):
    need(path.is_file() and not path.is_symlink(), "nonregular file or missing response")
    with path.open("rb") as f:
        raw = f.read(cap + 1)
    need(len(raw) <= cap, "oversized response")
    return raw


def inputs(root):
    raw = read(root / "manifest.json")
    need(sha(raw) == PIN, "manifest commitment")
    summary = json.loads(raw)
    need(summary["scale"] == "observed", "wrong scale")
    for key, name in (
        ("graph", "graph.nt"),
        ("requests", "requests.tsv"),
        ("expected", "expected.tsv"),
        ("timed", "timed.tsv"),
        ("diagnostics", "diagnostics.tsv"),
    ):
        need(sha(read(root / name)) == summary[key + "_sha256"], f"modified {name}")
    jobs = {}
    for line in read(root / "requests.tsv").decode("ascii").splitlines():
        name, query = line.split("\t")
        body = read(root / "queries" / f"{name}.rq")
        need(name not in jobs and body == (query + "\n").encode("ascii"), "bad query")
        jobs[name] = query
    need({f.name for f in (root / "queries").iterdir()} == {k + ".rq" for k in jobs}, "query inventory")
    rows = list(csv.DictReader(read(root / "expected.tsv").decode("ascii").splitlines(), delimiter="\t"))
    need([r["name"] for r in rows] == list(jobs) and len(rows) == summary["cases"], "request order")
    subset = "".join(f"{r['name']}\t{jobs[r['name']]}\n" for r in rows if r["timed"] == "1")
    need(read(root / "timed.tsv") == subset.encode("ascii"), "timed subset")
    return summary, jobs, rows


def unique(pairs):
    obj = dict(pairs)
    need(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def invalid_number(_):
    raise ValueError("unexpected numeric token")


def typed(raw, columns):
    obj = json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=unique,
        parse_int=invalid_number,
        parse_float=invalid_number,
        parse_constant=invalid_number,
    )
    need(isinstance(obj, dict) and obj.keys() == {"head", "results"}, "SELECT response")
    need(obj["head"] == {"vars": list(columns)}, "wrong projected order")
    result = obj["results"]
    need(
        isinstance(result, dict) and result.keys() == {"bindings"} and isinstance(result["bindings"], list),
        "bindings shape",
    )
    rows = []
    for binding in result["bindings"]:
        need(
            isinstance(binding, dict) and binding.keys() == set(columns), "hidden variable or unbound result"
        )
        values = []
        for k in columns:
            cell = binding[k]
            need(
                isinstance(cell, dict)
                and cell.keys() == {"type", "value"}
                and cell["type"] == "uri"
                and isinstance(cell["value"], str)
                and cell["value"].isascii(),
                "wrong RDF term",
            )
            values.append(cell["value"])
        rows.append(tuple(values))
    return rows


def compare(raw, expected):
    columns = tuple(expected["columns"].split(","))
    rows = typed(raw, columns)
    size, digest = commitment(rows, columns)
    need(len(rows) == int(expected["rows"]), "wrong row count")
    need(
        digest == expected["sha256"] == expected["body_sha256"] and size == int(expected["body_bytes"]),
        "ordered typed answer mismatch",
    )
    return digest


def grade(data, directory, jena):
    summary, _, expected = inputs(data)
    answers = directory / "answers" if jena else directory
    status = ["name\tstatus\tbytes\tsha256\n"]
    failures, errors, verified = {}, [], {}
    try:
        names = {p.name for p in answers.iterdir()}
        need(names == {r["name"] + ".json" for r in expected}, "answer inventory")
    except ERRORS as ex:
        errors.append(str(ex))
    for row in expected:
        name = row["name"]
        try:
            body = read(answers / f"{name}.json")
            status.append(f"{name}\tok\t{len(body)}\t{sha(body)}\n")
            verified[name] = compare(body, row)
        except ERRORS as ex:
            failures[name] = str(ex)[:180]
    if jena:
        table = "".join(status).encode("ascii")
        marker = (
            f"ARQ 5.4.0\t{summary['graph_sha256']}\t{summary['requests_sha256']}\t"
            f"{summary['cases']}\t{sha(table)}\n"
        ).encode("ascii")
        for filename, expected_bytes in (("status.tsv", table), ("complete", marker)):
            try:
                need(read(directory / filename) == expected_bytes, f"incorrect {filename}")
            except ERRORS as ex:
                errors.append(f"{filename} {ex}")
    return dict(
        ok=not failures and not errors,
        matched=len(verified),
        cases=len(expected),
        scale=summary["scale"],
        graph_sha256=summary["graph_sha256"],
        requests_sha256=summary["requests_sha256"],
        protocol="jena-5.4" if jena else "bare",
        errors=errors,
        failures=failures,
        verified=verified,
    )


def emit(data, name, out):
    _, jobs, expected = inputs(data)
    need(name in jobs, "unknown case")
    graph = Graph(read(data / "graph.nt"))
    q = parse(jobs[name])
    rows, _ = answer(graph, q)
    record = next(r for r in expected if r["name"] == name)
    need(
        commitment(rows, q.columns) == (int(record["body_bytes"]), record["sha256"]),
        "regenerated answer mismatch",
    )
    out.writelines(encoded(rows, q.columns))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--jena", type=Path, help="strict ObservedReplay root")
    group.add_argument("--answers", type=Path, help="bare NAME.json response folder")
    group.add_argument("--inputs", action="store_true", help="verify workload commitments only")
    group.add_argument("--emit", metavar="NAME", help="write the exact canonical reference to stdout")
    args = parser.parse_args()
    if args.inputs:
        summary, _, _ = inputs(args.data)
        print(json.dumps(summary, sort_keys=True))
        return 0
    if args.emit is not None:
        emit(args.data, args.emit, sys.stdout.buffer)
        return 0
    report = grade(args.data, args.jena or args.answers, args.jena is not None)
    print(json.dumps(report, sort_keys=True))
    return int(not report["ok"])


if __name__ == "__main__":
    sys.exit(main())
