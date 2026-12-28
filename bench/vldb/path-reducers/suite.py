"""Generate the packet and compare independent SELECT results. Python 3.9+."""

import argparse
from hashlib import sha256
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from oracle import expected
from packet import cases, graph

CASES = cases()
# Frozen data and strict SPARQL 1.1 answer digests for this exact synthetic suite.
GRAPH_SHA256 = "fb2e1b158343ae731758d2b416382bffcbe13f2088ee2df9522bc955bca3c1aa"
QUERY_SHA256 = "62bdf0d8ea2ad98776d74a19f7c2c83fd9d73ae66fa23d3c5bd811b7b819b7da"
ARQ_SHA256 = "d6f93f9c98e391084d33e474450a53a70ba9a54a009396c5295f201349fb8994"
MODES = ("off", "chain", "group", "power", "all")
OPERATORS = {"path-guarded-chain": "chain", "path-grouped": "group", "path-power": "power"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON member")
    return result


def canonical(row):
    return json.dumps(row, sort_keys=True, separators=(",", ":"))


def bindings(raw, case):
    doc = json.loads(raw, object_pairs_hook=unique)
    cols = case["cols"]
    require(isinstance(doc, dict) and set(doc) == {"head", "results"}, "SELECT document")
    require(doc["head"] == {"vars": cols}, "projection")
    results = doc["results"]
    require(isinstance(results, dict) and set(results) == {"bindings"}, "results")
    require(isinstance(results["bindings"], list), "bindings array")
    rows = []
    for row in results["bindings"]:
        require(isinstance(row, dict) and set(row) <= set(cols), "undeclared binding")
        for value in row.values():
            require(isinstance(value, dict) and all(isinstance(v, str) for v in value.values()), "term shape")
            keys = set(value)
            base = {"type", "value"}
            uri = value.get("type") == "uri" and keys == base
            literal = value.get("type") == "literal" and keys in (
                base,
                base | {"xml:lang"},
                base | {"datatype"},
            )
            require(uri or literal, "term kind or attributes")
        # Omitted bindings stay omitted. Canonicalize only JSON object key order.
        rows.append(canonical(row))
    return rows if case["ordered"] else sorted(rows)


def check(fetch):
    digest = sha256()
    total = 0
    for name, case in CASES.items():
        wanted = bindings(json.dumps(expected(case)), case)
        try:
            got = bindings(fetch(name, case), case)
        except ValueError as error:
            raise ValueError(f"{name} {error}") from error
        if wanted != got:
            i = next((i for i, (a, b) in enumerate(zip(wanted, got)) if a != b), min(len(wanted), len(got)))
            raise ValueError(f"{name} at {i}, expected {wanted[i : i + 1]}, got {got[i : i + 1]}")
        digest.update((name + "\t" + ",".join(case["cols"]) + "\n").encode())
        for row in got:
            digest.update((row + "\n").encode())
        total += len(got)
    require(len(CASES) == 57 and total == 511, "packet size changed")
    require(digest.hexdigest() == ARQ_SHA256, "strict answer digest changed")
    print(f"{len(CASES)} exact SELECTs, {total} rows")


def packet():
    data = graph().encode()
    requests = "".join(f"{name}\t{case['query']}\n" for name, case in CASES.items()).encode()
    require(sha256(data).hexdigest() == GRAPH_SHA256, "graph changed")
    require(sha256(requests).hexdigest() == QUERY_SHA256, "queries changed")
    return data, requests


def generate(folder):
    data, queries = packet()
    folder.mkdir()
    (folder / "graph.nt").write_bytes(data)
    (folder / "requests.tsv").write_bytes(queries)
    answers = folder / "expected"
    answers.mkdir()
    for name, case in CASES.items():
        doc = expected(case)
        if not case["ordered"]:
            doc["results"]["bindings"].sort(key=canonical)
        text = json.dumps(doc, sort_keys=True, indent=2)
        (answers / (name + ".json")).write_bytes((text + "\n").encode())
    print(f"{len(data.splitlines())} triples, {len(CASES)} queries and answer files")


def check_folder(folder):
    require({p.stem for p in folder.glob("*.json")} == set(CASES), "missing or extra result files")
    status = folder / "status.tsv"
    if status.exists():
        require(
            status.read_text().splitlines() == ["name\tstatus"] + [name + "\tok" for name in CASES],
            "ARQ execution status",
        )
    check(lambda name, _: (folder / (name + ".json")).read_bytes())


def run(binary, mode, data):
    # The engine caches its feature switches on first use. Each CLI invocation
    # is a new process, with unrelated experimental switches removed.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_"))}
    env.update(RAYON_NUM_THREADS="1", TRIPLELIGHT_TRACE_PLAN="1")
    if mode != "off":
        env["TL_PATH_REDUCE"] = mode
    hits = Counter()
    controls = []

    def fetch(name, case):
        args = [binary, "query", data, case["query"], "--parallel-load=1"]
        proc = subprocess.run(args, env=env, capture_output=True, timeout=30)
        require(proc.returncode == 0, f"CLI exit {proc.returncode}")
        strategies = re.findall(r"^plan_trace strategy=(\S+)", proc.stderr.decode(), re.M)
        used = {OPERATORS[s] for s in strategies if s in OPERATORS}
        target = case["target"]
        if target != "control" and mode in (target, "all"):
            require(target in used, f"missing {target} admission")
        require(mode == "all" or used <= {mode}, f"unexpected reducer {used}")
        if target == "control" and used:
            controls.append(name)
        hits.update(used)
        return proc.stdout

    print(mode, end=" ")
    check(fetch)
    print("admitted queries", dict(sorted(hits.items())), "controls", controls)


def selftest():
    require(len(graph().splitlines()) == 120, "graph size")
    check(lambda _, case: json.dumps(expected(case)))

    def mutate(name, change, equal=False):
        case = CASES[name]
        doc = expected(case)
        original = bindings(json.dumps(doc), case)
        change(doc["results"]["bindings"])
        require((bindings(json.dumps(doc), case) == original) == equal, f"mutation failed {name}")

    mutate("group.sequence", lambda rows: rows.reverse())
    mutate("power.bag", lambda rows: rows.reverse(), equal=True)
    mutate("power.repeated", lambda rows: rows.pop())
    mutate(
        "chain.optional",
        lambda rows: next(r for r in rows if "flag" not in r).update(
            flag={"type": "uri", "value": "urn:none"}
        ),
    )
    mutate(
        "group.optional",
        lambda rows: next(r for r in rows if "label" in r)["label"].update({"xml:lang": "de"}),
    )
    mutate("chain.count", lambda rows: rows[0]["n"].update(datatype="http://www.w3.org/2001/XMLSchema#int"))
    mutate("chain.count", lambda rows: rows[0]["n"].update(value="06"))
    one = CASES["chain.count"]
    malformed = [
        '{"head":{"vars":["n"]},"head":{"vars":["n"]},"results":{"bindings":[]}}',
        '{"head":{"vars":["wrong"]},"results":{"bindings":[]}}',
        '{"head":{"vars":["n"]},"results":{"bindings":[{"n":null}]}}',
    ]
    for raw in malformed:
        try:
            bindings(raw, one)
        except ValueError:
            continue
        raise ValueError("malformed answer accepted")
    print("7 comparison controls and 3 malformed answers passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    commands.add_parser("selftest")
    for name in ("generate", "check"):
        commands.add_parser(name).add_argument("folder", type=Path)
    cli = commands.add_parser("run")
    cli.add_argument("binary", type=Path)
    cli.add_argument("modes", nargs="+", choices=MODES)
    args = parser.parse_args()
    packet()
    if args.command == "generate":
        generate(args.folder)
    elif args.command == "check":
        check_folder(args.folder)
    elif args.command == "run":
        with tempfile.TemporaryDirectory(dir=".") as folder:
            data = Path(folder) / "graph.nt"
            data.write_bytes(graph().encode())
            for mode in args.modes:
                run(args.binary.resolve(), mode, data)
    else:
        selftest()


if __name__ == "__main__":
    main()
