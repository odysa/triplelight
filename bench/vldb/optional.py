#!/usr/bin/env python3
"""Generate and check synthetic OPTIONAL queries with and without an HTTP memory budget."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from urllib.error import HTTPError
from urllib.request import Request, urlopen

if __package__:
    from .run_queries import canonical, measure, server
else:
    from run_queries import canonical, measure, server


NS = "urn:optional:"
PREFIX = f"PREFIX : <{NS}>"
INT = "http://www.w3.org/2001/XMLSchema#integer"


def keys(i):
    return f"r{i}", f"k{i // 200}"


def graph(n):
    for i in range(n):
        row, key = keys(i)
        yield row, "key", key
        if i % 5 == 0:
            yield row, "a", i % 73
        if i % 7 == 0:
            for j in range(1 + i % 3):
                yield row, "b", f"y{i % 89}-{j}"
    for k in range((n + 199) // 200):
        if k % 3:
            for j in range(2 + k % 5):
                yield f"k{k}", "c", f"z{j}"
    for i in range(3):
        yield f"r{i}", "rare", i


def write_graph(path, n):
    digest = hashlib.sha256()
    with path.open("xb") as out:
        for count, (s, p, o) in enumerate(graph(n), 1):
            obj = f'"{o:02}"^^<{INT}>' if isinstance(o, int) else f"<{NS}{o}>"
            triple = f"<{NS}{s}> <{NS}{p}> {obj} .\n".encode()
            out.write(triple)
            digest.update(triple)
    return {"items": n, "triples": count, "sha256": digest.hexdigest()}


def term(v):
    if isinstance(v, int):
        return {"type": "literal", "datatype": INT, "value": f"{v:02}"}
    return {"type": "uri", "value": NS + v}


def expected(columns, rows):
    bindings = [{col: term(v) for col, v in zip(columns, row, strict=True) if v is not None}
                for row in rows]
    data = {"head": {"vars": columns}, "results": {"bindings": bindings}}
    return canonical(json.dumps(data), False)


def cases(n):
    """Independent bag oracle. None is an unbound variable and duplicate rows survive."""
    def a(i):
        return i % 73 if i % 5 == 0 else None

    def b(i):
        return [f"y{i % 89}-{j}" for j in range(1 + i % 3)] if i % 7 == 0 else [None]

    def c(i):
        k = i // 200
        return [f"z{j}" for j in range(2 + k % 5)] if k % 3 else [None]

    def inverse(i):
        x = a(i)
        if x is None:
            return [(j, f"r{j}") for j in range(3)]
        return [(x, f"r{x}" if x < 3 else None)]

    seed = "?r :key ?k"
    sparse = seed + " OPTIONAL { ?r :a ?x }"
    adjacent = seed + " OPTIONAL { ?k :c ?z }"
    second = " OPTIONAL { ?r :b ?y }"
    yield "control", "r k", seed, (keys(i) for i in range(n))
    yield "bound", "r k", seed + " OPTIONAL { ?r :key ?k }", (keys(i) for i in range(n))
    yield "sparse", "r k x", sparse, ((*keys(i), a(i)) for i in range(n))
    yield "adjacent", "r k z", adjacent, ((*keys(i), z) for i in range(n) for z in c(i))
    yield "two", "r k x y", sparse + second, (
        (*keys(i), a(i), y) for i in range(n) for y in b(i))
    yield "fused", "r k z y", adjacent + second, (
        (*keys(i), z, y) for i in range(n) for z in c(i) for y in b(i))
    yield "nested", "r k x q", sparse + " OPTIONAL { ?q :rare ?x }", (
        (*keys(i), x, q) for i in range(n) for x, q in inverse(i))
    yield "guarded", "r k x", seed + " OPTIONAL { ?r :a ?x FILTER(BOUND(?x)) }", (
        (*keys(i), a(i)) for i in range(n))
    yield "mixed", "tag r k", (
        "VALUES (?tag ?r ?k) { (:inv UNDEF :k0) (:all UNDEF UNDEF) "
        "(:one :r4 UNDEF) (:all UNDEF UNDEF) (:miss :r8 :k1) } OPTIONAL { ?r :key ?k }"
    ), mixed(n)
    tags = [f"t{i}" for i in range(8)]
    values = " ".join(f":{t}" for t in tags)
    yield "standalone", "tag r x", (
        f"VALUES ?tag {{ {values} }} OPTIONAL {{ {{ SELECT ?r ?x WHERE {{ ?r :a ?x }} LIMIT {n} }} }}"
    ), ((t, keys(i)[0], a(i)) for t in tags for i in range(0, n, 5))


def mixed(n):
    for i in range(min(200, n)):
        yield "inv", *keys(i)
    for _ in range(2):
        for i in range(n):
            yield "all", *keys(i)
    yield "one", *keys(4)
    yield "miss", "r8", "k1"


def prepare(directory, binary, n):
    directory.mkdir(parents=True)
    queries = directory / "queries"
    queries.mkdir()
    source = directory / "data.nt"
    info = write_graph(source, n)
    answers = {}
    for name, names, pattern, rows in cases(n):
        cols = names.split()
        selection = " ".join(f"?{x}" for x in cols)
        query = f"{PREFIX} SELECT {selection} WHERE {{ {pattern} }}\n"
        (queries / f"{name}.rq").write_text(query)
        answers[name] = {"bag": expected(cols, rows), "empty": expected(cols, []),
                         "query_sha256": hashlib.sha256(query.encode()).hexdigest()}
    subprocess.run([binary, "build-disk", source, directory / "store",
                    "--parallel-load=1", "--orders=4", "--build-external"], check=True)
    info["manifest_sha256"] = hashlib.sha256((directory / "store/MANIFEST").read_bytes()).hexdigest()
    manifest = dict(dataset=info, answers=answers)
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


def request(url, query):
    req = Request(url, data=query.encode(), headers={
        "Content-Type": "application/sparql-query", "Accept": "application/sparql-results+json"})
    with urlopen(req, timeout=180) as response:
        return response.read()


def peak_kib(pid):
    status = Path(f"/proc/{pid}/status")
    if status.exists():
        for line in status.read_text().splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1])
    return None


def refusal(binary, directory, n):
    # At least 65,536 results, even on small fixtures. Use a separate
    # server so this stress check cannot warm the timed process.
    copies = (65536 + n - 1) // n
    q = f"{PREFIX} SELECT * WHERE {{ VALUES ?tag {{ {':same ' * copies} }} OPTIONAL {{ ?r :key ?k }} }}"
    with server(binary, directory / "store", True, query_memory_mib=1) as (url, pid):
        try:
            request(url, q)
        except HTTPError as error:
            message = error.read().decode()
            if error.code != 503 or "memory" not in message.lower():
                raise
        else:
            raise RuntimeError("expected a 1 MiB memory refusal")
        follow_up = canonical(request(url, f"{PREFIX} SELECT ?k WHERE {{ :r0 :key ?k }}"), False)
        if follow_up != expected(["k"], [("k0",)]):
            raise RuntimeError("incorrect answer after a memory refusal")
        return dict(memory_mib=1, status=503, message=message, follow_up=follow_up,
                    expected_rows=copies * n, server_peak_kib=peak_kib(pid))


def check_case(url, query, oracle, runs):
    # Keep request one and compare row order in addition to the independent
    # bag oracle. The read used for the oracle falls outside all timings.
    full = measure(url, query, runs, ordered=True)
    body = request(url, query)
    if canonical(body, False) != oracle["bag"] or canonical(body, True) != full["rows_sha256"]:
        raise RuntimeError("wrong typed bag or unstable output order")
    skip = measure(url, f"{query} OFFSET {oracle['bag'][0]}", runs, ordered=True)
    if skip["rows_sha256"] != oracle["empty"]:
        raise RuntimeError("expected an empty result after OFFSET")
    return dict(full=full, offset=skip)


def verify_modes(info, report):
    queries = {name: v["query_sha256"] for name, v in info["answers"].items()}
    if report["manifest_sha256"] != info["dataset"]["manifest_sha256"] or report["query_sha256"] != queries:
        raise RuntimeError("modes report used different inputs")
    answers = {name: v["bag"] for name, v in info["answers"].items()}
    if {name: v["answer"] for name, v in report["queries"].items()} != answers:
        raise RuntimeError("modes report does not match the typed oracle")


def run(args, info):
    if hashlib.sha256((args.directory / "store/MANIFEST").read_bytes()).hexdigest() != info["dataset"]["manifest_sha256"]:
        raise RuntimeError("store manifest changed")
    report = dict(dataset=info["dataset"], query_memory_mib=args.query_memory_mib, stats=True,
                  rayon_threads=os.getenv("RAYON_NUM_THREADS"), runs=args.runs, engines={})
    orders = {}
    for label, binary in [("base", args.binary), ("candidate", args.candidate)]:
        if not binary:
            continue
        result = dict(binary_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(), cases={})
        report["engines"][label] = result
        with server(binary, args.directory / "store", True, query_memory_mib=args.query_memory_mib) as (url, pid):
            result["ready_peak_kib"] = peak_kib(pid)
            for name, answer in info["answers"].items():
                query = (args.directory / "queries" / f"{name}.rq").read_text()
                if hashlib.sha256(query.encode()).hexdigest() != answer["query_sha256"]:
                    raise RuntimeError(f"{name}: fixture query changed")
                item = check_case(url, query, answer, args.runs)
                digest = item["full"]["rows_sha256"]
                if orders.setdefault(name, digest) != digest:
                    raise RuntimeError(f"{name}: output order differs between binaries")
                item.update(server_peak_kib=peak_kib(pid), bag=answer["bag"], query_sha256=answer["query_sha256"])
                result["cases"][name] = item
                print(label, name, digest[0], *(round(item[mode]["median_ms"], 3)
                                                for mode in ("full", "offset")), flush=True)
        result["refusal"] = refusal(binary, args.directory, info["dataset"]["items"])
    args.report.write_text(json.dumps(report, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    make = sub.add_parser("prepare")
    compare = sub.add_parser("run")
    check = sub.add_parser("verify-modes")
    for cmd in (make, compare, check):
        cmd.add_argument("directory", type=Path)
    for cmd in (make, compare):
        cmd.add_argument("--binary", type=Path, required=True)
    make.add_argument("--items", type=int, default=20000)
    check.add_argument("report", type=Path)
    compare.add_argument("report", type=Path)
    compare.add_argument("--candidate", type=Path)
    compare.add_argument("--query-memory-mib", type=int)
    compare.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    if args.mode == "prepare":
        if args.items < 10:
            parser.error("--items must be at least 10")
        prepare(args.directory, args.binary, args.items)
        return
    info = json.loads((args.directory / "manifest.json").read_text())
    if args.mode == "verify-modes":
        verify_modes(info, json.loads(args.report.read_text()))
        print(f"{len(info['answers'])} typed answers match")
    elif args.runs < 1:
        parser.error("--runs must be positive")
    else:
        run(args, info)


if __name__ == "__main__":
    main()
