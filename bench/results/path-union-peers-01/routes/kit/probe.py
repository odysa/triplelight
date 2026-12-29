#!/usr/bin/env python3
"""Compare direct CLI input routes by exact N-Triples and SPARQL graph identity."""

import argparse
from collections import Counter
from hashlib import sha256
from itertools import combinations, permutations
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BINARY = "c16175c93b476022c92152ac58e33678d3fab9e92346d19aa5b90ed81fcc30d7"
GRAPHS = {
    "small": "0ee9eb027d53646702a24a7c0952e5509248c98b201856ad80366fb76e6c3686",
    "expanded": "880944bbf75b1023204e906a214a1e7eeeb8bb4281315a1a035973e228cf8732",
}
QUERY = "SELECT ?s ?p ?o WHERE { ?s ?p ?o }"
ENV = {"LC_ALL": "C", "PATH": "/usr/bin:/bin", "RAYON_NUM_THREADS": "1"}
LIMIT = 32 << 20
TIMEOUT = 45
VARS = ["s", "p", "o"]
IRI = r"<https://example[.]org/union/[A-Za-z0-9_.-]+>"
BLANK = r"_:[a-zA-Z0-9_][a-zA-Z0-9_-]*"
TERM = f"(?:{IRI}|{BLANK})"
TRIPLE = re.compile(rf"({TERM})[ \t]+({IRI})[ \t]+({TERM})[ \t]*[.][ \t]*")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def file_digest(path):
    h = sha256()
    with path.open("rb") as src:
        while part := src.read(1 << 20):
            h.update(part)
    return h.hexdigest()


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def decode(data):
    def unique(pairs):
        d = dict(pairs)
        require(len(d) == len(pairs), "duplicate JSON key")
        return d

    def invalid(word):
        raise ValueError("nonfinite JSON number")

    return json.loads(data.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid)


def nt(data):
    """Deliberately limited to the lexical alphabet of these fixtures."""
    triples = []
    for line in data.decode("ascii").splitlines():
        if line.startswith("#") or not line:
            continue
        match = TRIPLE.fullmatch(line)
        require(match, "unsupported N-Triples line")
        triples.append(match.groups())
    return triples


def term(cell):
    require(type(cell) is dict and set(cell) == {"type", "value"}, "RDF cell")
    kind, value = cell["type"], cell["value"]
    require(type(value) is str, "term value")
    if kind == "uri":
        token = f"<{value}>"
        require(re.fullmatch(IRI, token), "IRI")
    else:
        token = "_:" + value
        require(kind == "bnode" and re.fullmatch(BLANK, token), "blank label")
    return token


def srj(data):
    doc = decode(data)
    require(type(doc) is dict and set(doc) == {"head", "results"}, "JSON envelope")
    require(doc["head"] == {"vars": VARS}, "ordered SELECT variables")
    results = doc["results"]
    require(type(results) is dict and set(results) == {"bindings"}, "results")
    rows = results["bindings"]
    require(type(rows) is list and len(rows) <= 100_000, "binding count")
    out = []
    for row in rows:
        require(type(row) is dict and set(row) == set(VARS), "binding variables")
        triple = tuple(term(row[k]) for k in VARS)
        require(triple[1].startswith("<"), "non-IRI predicate")
        out.append(triple)
    return out


def partition(rows):
    named, other, names = Counter(), [], set()
    for triple in rows:
        labels = [t for t in triple if t.startswith("_:")]
        if labels:
            names.update(labels)
            other.append(triple)
        else:
            named[triple] += 1
    return named, other, sorted(names)


def match(need, output):
    """Exhaustive bijection on <=5 source blanks, plus fail-only single-pair witnesses."""
    named, edges, wanted = partition(need)
    plain, observed, seen = partition(output)
    index = {t: i for i, t in enumerate(need, 1)}
    require(len(index) == len(need) and len(wanted) <= 5, "unexpected reference graph")
    report = {
        "pass": False, "triples": len(output), "duplicate_rows": len(output) - len(set(output)),
        "blanks": len(seen), "named_missing": (named - plain).total(),
        "named_extra": (plain - named).total(), "blank_edges": len(observed),
        "bijections": 0, "single_merge_witnesses": [],
    }
    if named != plain or len(edges) != len(observed):
        return report
    if len(seen) not in {len(wanted), len(wanted) + 1}:
        return report
    exact = len(seen) == len(wanted)
    target = Counter(edges)
    for pair in ([()] if exact else combinations(seen, 2)):
        domain = [n for n in seen if n not in pair[1:]]
        for assignment in permutations(wanted):
            rename = dict(zip(domain, assignment, strict=True))
            if pair:
                rename[pair[1]] = rename[pair[0]]
            mapped = [tuple(rename.get(x, x) for x in t) for t in observed]
            if Counter(mapped) != target:
                continue
            if exact:
                report["bijections"] += 1
                continue
            roles = []
            for label in pair:
                roles.append(sorted(
                    [index[t], VARS[k]]
                    for original, t in zip(observed, mapped, strict=True)
                    for k, x in enumerate(original) if x == label
                ))
            report["single_merge_witnesses"].append({
                "source_blank": rename[pair[0]], "occurrence_groups": sorted(roles)
            })
    report["single_merge_witnesses"].sort(key=encode)
    report["pass"] = report["bijections"] > 0
    return report


def graphs():
    inputs = {}
    for key, pin in GRAPHS.items():
        data = (HERE / "graphs" / (key + ".nt")).read_bytes()
        require(digest(data) == pin, key + " graph mismatch")
        inputs[key] = data
    left = b"<https://example.org/union/alpha> <https://example.org/union/p> _:A .\n"
    right = b"_:A <https://example.org/union/q> <https://example.org/union/beta> .\n"
    bare = left + right
    pad = b"#" + b"x" * (32768 - len(bare) - 2) + b"\n"
    inputs.update(two=bare, below=left + pad[:1] + pad[2:] + right,
                  far=left + pad + right, near=pad + bare)
    return inputs


ROUTES = {
    "file": ["--file", "graph.nt"],
    "stdin": ["--format", "nt"],
    "explicit": ["--format", "nt", "--file", "graph.nt"],
}


def operations(route):
    query = ["query", "--location", "db", "--query", QUERY, "--results-format", "srj"]
    dump = ["dump", "--location", "db", "--format", "nt", "--graph", "default"]
    return {
        "load": ["load", "--location", "db", *ROUTES[route]],
        "pre-srj": query, "pre-nt": dump, "optimize": ["optimize", "--location", "db"],
        "post-srj": query, "post-nt": dump,
    }


def plan(inputs, binary):
    require(re.fullmatch("[0-9a-f]{64}", binary), "binary digest")
    specs, jobs = {}, []
    routes = list(ROUTES)
    for i, (key, data) in enumerate(inputs.items()):
        rows = nt(data)
        named, edges, names = partition(rows)
        require(len(set(rows)) == len(rows), "duplicate input")
        specs[key] = {"bytes": len(data), "sha256": digest(data), "triples": len(rows),
                      "named": named.total(), "blank_edges": len(edges), "blanks": len(names)}
        start = i % len(routes)
        for route in routes[start:] + routes[:start]:
            jobs.append({"case": key, "route": route, "id": f"{len(jobs)+1:02d}-{key}-{route}"})
    return {
        "schema": "blank-route-01", "program": file_digest(Path(__file__)),
        "binary": binary, "primary_build": binary == BINARY, "version": "oxigraph 0.5.14",
        "environment": ENV, "timeout_seconds": TIMEOUT, "decode_cap": LIMIT,
        "inputs": specs, "jobs": jobs, "order": list(operations("file")),
        "operations": {route: operations(route) for route in routes},
        "stdin_only": "stdin/load", "version_argv": ["--version"],
    }


def put(path, data):
    with path.open("xb") as stream:
        stream.write(data)


def success(event):
    return event["status"] == "exit" and event["code"] == 0


def step(raw, cwd, exe, action, argv, source, pipe, blocked):
    """Run when exe is supplied. Otherwise replay the exact same operation contract."""
    sink = raw / (action + ".out")
    err = raw / (action + ".err")
    log = raw / (action + ".json")
    common = {"argv": argv, "graph_sha256": source, "stdin_sha256": source if pipe else None}
    if exe is not None:
        require(not source or file_digest(cwd / "graph.nt") == source, "changed input")
        with sink.open("xb") as out, err.open("xb") as stderr:
            if blocked:
                status, code = "skip-" + blocked, None
            else:
                try:
                    payload = (cwd / "graph.nt").read_bytes() if pipe else None
                    if pipe:
                        require(digest(payload) == source, "stdin mismatch")
                    result = subprocess.run(
                        [str(exe), *argv], cwd=cwd, env=ENV, check=False,
                        stdin=None if pipe else subprocess.DEVNULL, input=payload,
                        timeout=TIMEOUT, stdout=out, stderr=stderr,
                    )
                    status, code = "exit", result.returncode
                except subprocess.TimeoutExpired:
                    status, code = "timeout", None
                except OSError as exc:
                    status, code = "spawn-error", exc.errno
        require(not source or file_digest(cwd / "graph.nt") == source, "input mutated")
        put(log, encode({**common, "status": status, "code": code}))
    event = decode(log.read_bytes())
    require(type(event) is dict and set(event) == {*common, "status", "code"}, "step schema")
    require(all(event[k] == v for k, v in common.items()), "step contract")
    status, code = event["status"], event["code"]
    if blocked:
        require(status == "skip-" + blocked and code is None, "skip reason")
        require(sink.stat().st_size == err.stat().st_size == 0, "skipped with output")
    else:
        require((status in {"exit", "spawn-error"} and type(code) is int)
                or (status == "timeout" and code is None), "exit status")
    return {"status": status, "code": code, "stdout": file_digest(sink), "stderr": file_digest(err)}


def inspect_graph(case, action, rows, event):
    if not success(event):
        return {"pass": False, "reason": "unavailable"}
    path = case / (action + ".out")
    if path.stat().st_size > LIMIT:
        return {"pass": False, "reason": "decode cap"}
    parser = srj if action.endswith("-srj") else nt
    try:
        return match(rows, parser(path.read_bytes()))
    except (ValueError, TypeError, RecursionError) as exc:
        return {"pass": False, "reason": "decode error", "type": type(exc).__name__}


def process(root, registration, inputs, exe=None):
    raw = root / "raw"
    work = root / "stores"
    if exe is not None:
        raw.mkdir()
        work.mkdir()
    version = step(raw, work, exe, "version", registration["version_argv"], None, False, "")
    version_ok = success(version) and (raw / "version.out").read_bytes() == (
        registration["version"] + "\n").encode()
    report = {"version": version, "version_ok": version_ok, "jobs": [], "exact": 0,
              "checks": 0, "failed_steps": 0, "skipped_steps": 0}
    for job in registration["jobs"]:
        ident, key, route = job["id"], job["case"], job["route"]
        dst, cwd = raw / ident, work / ident
        data, source = inputs[key], registration["inputs"][key]["sha256"]
        if exe is not None:
            dst.mkdir()
            cwd.mkdir()
            put(cwd / "graph.nt", data)
        rows = nt(data)
        blocked = "" if version_ok else "version"
        events, checks = {}, {}
        for action in registration["order"]:
            argv = registration["operations"][route][action]
            pipe = route == "stdin" and action == "load"
            event = step(dst, cwd, exe, action, argv, source, pipe, blocked)
            events[action] = event
            if blocked:
                report["skipped_steps"] += 1
            elif not success(event):
                report["failed_steps"] += 1
                if action in {"load", "optimize"}:
                    blocked = action
            if action not in {"load", "optimize"}:
                checks[action] = inspect_graph(dst, action, rows, event)
                report["checks"] += 1
                report["exact"] += int(checks[action]["pass"])
        report["jobs"].append({"id": ident, "events": events, "checks": checks})
    report["pass"] = version_ok and report["exact"] == report["checks"] and not report["failed_steps"]
    return report


def inventory(root, registration):
    expected = {"version." + ext for ext in ("out", "err", "json")}
    expected.update(job["id"] + "/" + action + "." + ext
                    for job in registration["jobs"] for action in registration["order"]
                    for ext in ("out", "err", "json"))
    actual = set()
    for path in (root / "raw").rglob("*"):
        require(not path.is_symlink(), "symlink in raw data")
        if not path.is_dir():
            require(path.is_file(), "non-file output")
            actual.add(path.relative_to(root / "raw").as_posix())
    require(expected == actual, "raw inventory mismatch")
    files = {"raw/" + name for name in expected} | {"plan.json", "report.json"}
    lines = []
    for name in sorted(files):
        path = root / name
        require(path.is_file() and not path.is_symlink(), "invalid artifact")
        lines.append(f"{file_digest(path)}  {name}\n")
    return "".join(lines).encode()


def summarize(report):
    print("checks", report["checks"], "exact", report["exact"],
          "failed_steps", report["failed_steps"], "skipped_steps", report["skipped_steps"])
    print("case-route   pre-srj pre-nt post-srj post-nt     entries are equality flag and blank count")
    for job in report["jobs"]:
        row = []
        for check in job["checks"].values():
            row.append(("=" if check["pass"] else "!") + str(check.get("blanks", "?")))
        print(job["id"], *row)


def main():
    command = argparse.ArgumentParser(description=__doc__)
    command.add_argument("action", choices=["plan", "run", "audit"])
    command.add_argument("--binary-sha", default=BINARY)
    command.add_argument("--root", type=Path)
    command.add_argument("--ox", type=Path)
    command.add_argument("--pin")
    command.add_argument("--receipt")
    args = command.parse_args()
    inputs = graphs()
    registration = plan(inputs, args.binary_sha)
    design = encode(registration)
    if args.action == "plan":
        print(design.decode(), end="")
        print("plan_sha256=" + digest(design), file=sys.stderr)
        return 0
    require(args.pin == digest(design), "plan pin mismatch")
    require(args.root is not None, "missing --root")
    root = args.root.resolve()
    os.umask(0o077)
    if args.action == "run":
        require(args.ox is not None and args.receipt is None, "run arguments")
        exe = args.ox.resolve()
        require(exe.is_file() and file_digest(exe) == args.binary_sha, "executable digest mismatch")
        root.mkdir()
        put(root / "plan.json", design)
        report = process(root, registration, inputs, exe)
        require(file_digest(exe) == args.binary_sha, "executable changed")
        put(root / "report.json", encode(report))
        receipt = inventory(root, registration)
        put(root / "SHA256SUMS", receipt)
    else:
        require(args.ox is None and args.receipt, "audit arguments")
        require((root / "plan.json").read_bytes() == design, "changed plan")
        receipt = inventory(root, registration)
        require((root / "SHA256SUMS").read_bytes() == receipt, "changed inventory")
        require(digest(receipt) == args.receipt, "external receipt mismatch")
        report = process(root, registration, inputs)
        require((root / "report.json").read_bytes() == encode(report), "changed interpretation")
    print("receipt_sha256=" + digest(receipt))
    summarize(report)
    return 0 if report["pass"] else 3


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, TypeError, RecursionError, ValueError) as error:
        print("incomplete or invalid:", error, file=sys.stderr)
        sys.exit(2)
