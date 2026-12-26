"""Collect or audit separate, isolated-only answers from original WDBench path witnesses."""

import argparse
from collections import Counter
import inspect
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from . import hdt_witness_scope as scope
from .hdt_pairs import PairWorker, identity
from docs.vldb.anchors.terms import term
from docs.vldb.cardinality import java, volume_io
from audit_pack import LIMITS, encoded, fingerprint, parse, require, same, sha, uint
from prepare import digest, manifest
import run
from worker import session


PLAN = java.RESULTS / "wd-hdt-witness/registration.json"
REGISTRATION = "171588bebc3437b7390299e536fc66d4d7cfa2294e3f26e932e69608a8140ed6"
ENGINE = "HdtWitness / hdt-java 3.0.10 / ARQ 4.3.2 syntax / derived-55-v1"
REQUIRED = {"HdtWitness", "HdtWitness$Query", "HdtWitness$Closure", "HdtWitness$Bag", "HdtIndex",
            "HdtVariant", "HdtReference", "VolumeMeter", "VolumeGraph", "PathBlock"}
ENGINE_FAILURES = {"timeout", "error", "unsupported", "oversized_rows", "oversized_bytes"}
FRAME_FAILURES = {"invalid_answer", "unsupported_bnode", "oversized_bytes"}


def verifier_hashes():
    functions = (scope.shape, scope.controls, compile_tool, decode, observe, outcome, summarize, collect)
    return {fn.__name__: digest(inspect.getsource(fn).encode()) for fn in functions}


def register(source):
    plan, cases = scope.register(source)
    plan["verifier_sha256"] = verifier_hashes()
    return plan, cases


def registered(source):
    plan, cases = register(source)
    raw = PLAN.read_bytes()
    require(digest(raw) == REGISTRATION and raw == encoded(plan), "changed HDT witness registration")
    return plan, cases


def compile_tool(tool, directory, cases, plan):
    """Compile only registered sources. Feed the entire unmodified panel through the syntax gate."""
    _, jars = java.dependencies()
    library = (tool / "lib").resolve(strict=True)
    actual = {"lib/" + jar.name: digest(jar.read_bytes()) for jar in sorted(library.glob("*.jar"))}
    require(same(actual, jars), "wrong Java dependency set")
    classes = directory / "classes"
    classes.mkdir()
    cp = os.pathsep.join(str(library / Path(name).name) for name in sorted(jars))
    java.execute(directory, "compile", ["javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC",
                                       "--release", "17", "-cp", cp, "-d", classes, *scope.SOURCES])
    hashes = {p.stem: digest(p.read_bytes()) for p in sorted(classes.glob("*.class"))}
    require(REQUIRED <= hashes.keys(), "incomplete build")
    limits = plan["limits"]
    command = ["java", f"-XX:ActiveProcessorCount={limits['processors']}", "-XX:+ExitOnOutOfMemoryError",
               f"-Xmx{limits['heap_mib']}m", f"-Djava.io.tmpdir={directory}",
               f"-XX:ErrorFile={directory}/jvm-%p.log", "-cp", str(classes) + os.pathsep + cp, "HdtWitness"]
    result = java.execute(directory, "syntax", command, b"".join(c.query + b"\n" for c in cases))
    require(result == syntax(plan), "unexpected witness query syntax")
    return command, dict(registration=REGISTRATION, engine=ENGINE, java=volume_io.version(),
                         classes=hashes, jars=digest(encoded(jars)), syntax=digest(result))


def syntax(plan):
    return "".join(plan["syntax"][key] + "\n" for key in plan["order"]).encode("ascii")


def decode(raw, n, names):
    """The registered fragment fully binds every column. Preserve all occurrences."""
    require(uint(n) and n <= LIMITS["max_rows"] and raw.endswith(b"\n") and len(raw) <= LIMITS["max_bytes"],
            "incomplete or oversized frame")
    lines = [] if raw == b"\n" else raw[:-1].decode("ascii").split("\n")
    require(len(lines) == n and names == [f"x{i + 1}" for i in range(len(names))] and 1 <= len(names) <= 4,
            "wrong row count or projection")
    rows = [dict(zip(names, map(term, line.split(" ")), strict=True)) for line in lines]
    body = json.dumps(dict(head=dict(vars=names), results=dict(bindings=rows)),
                      ensure_ascii=False, separators=(",", ":")).encode()
    if len(body) > LIMITS["max_bytes"]:
        return dict(status="oversized_bytes")
    del rows, lines
    checked = run.check_body(body, set(names), LIMITS["max_rows"], n, run.ISOLATED_BNODES)
    return dict(checked, json_bytes=len(body))


def observe(worker, case):
    sample, body = worker.ask(case.query)
    sample.update(case=case.key, query_sha256=digest(case.query))
    if body is not None:
        sample.update(wire_bytes=len(body))
        try:
            sample.update(decode(body, sample["hdt_rows"], sorted(case.variables)))
        except (ValueError, TypeError, KeyError):
            sample["status"] = "invalid_answer"
    return sample


def outcome(row, plan):
    key, status = row["case"], row["status"]
    fields = {"case", "query_sha256", "status", "start", "wall_ns"}
    require(row["query_sha256"] == plan["query_sha256"][key] and uint(row["wall_ns"], 1), "invalid exchange")
    if "aborted" in row:
        require(row.keys() == fields | {"aborted", "worker_exit"} and row["aborted"] is True
                and (row["worker_exit"] is None or type(row["worker_exit"]) is int)
                and status in {"client_timeout", "transport_error"}, "invalid aborted exchange")
        return status
    fields.add("hdt_ns")
    require(uint(row["hdt_ns"]) and row["hdt_ns"] <= row["wall_ns"], "invalid engine duration")
    if "wire_bytes" not in row:
        require(status in ENGINE_FAILURES and row.keys() == fields, "invalid engine refusal")
        return status
    fields.update({"wire_bytes", "hdt_rows"})
    require(uint(row["wire_bytes"], 1) and row["wire_bytes"] <= LIMITS["max_bytes"]
            and uint(row["hdt_rows"]), "invalid HDT frame")
    if "json_bytes" in row:
        fields.add("json_bytes")
        require(uint(row["json_bytes"], 1) and row["json_bytes"] <= LIMITS["max_bytes"], "invalid JSON size")
    if status != "ok":
        require(status in FRAME_FAILURES and row.keys() == fields, "partial answer claim")
        return status
    fields.add("typed")
    if "blank_nodes" in row:
        fields.add("blank_nodes")
        require(uint(row["blank_nodes"], 1) and row["blank_nodes"] <= row["hdt_rows"], "invalid blank count")
    bag = row["typed"]
    require(row.keys() == fields and "json_bytes" in row and fingerprint(bag) and row["hdt_rows"] == bag[0]
            and row["hdt_ns"] <= LIMITS["timeout_s"] * 10**9
            and row["wall_ns"] <= (LIMITS["timeout_s"] + LIMITS["grace_s"]) * 10**9, "invalid complete answer")
    blanks = row.get("blank_nodes", 0)
    if key in plan["controls"]:
        control = plan["controls"][key]
        return ("match" if same(bag, control["typed"]) and blanks == control.get("blank_nodes", 0)
                else "control_mismatch")
    if bag[0] != plan["targets"][key]["rows"]:
        return "length_mismatch"
    return "isolated" if blanks else "missing_blank"


def summarize(rows, plan):
    n = len(plan["controls"])
    require(len(rows) in (n, len(plan["order"])), "partial witness ledger")
    statuses, accepted = {}, {}
    start = 1
    for key, row in zip(plan["order"][:len(rows)], rows, strict=True):
        require(key == row["case"] and uint(row["start"]) and row["start"] == start, "unexpected assignment")
        statuses[key] = outcome(row, plan)
        if statuses[key] == "isolated":
            accepted[key] = row
        start += int(row.get("aborted", False))
    controls = {k: statuses[k] for k in plan["controls"]}
    require(all(s == "match" for s in controls.values()) == (len(rows) == len(plan["order"])),
            "wrong control gate")
    targets = {k: statuses.get(k, "unattempted") for k in plan["targets"]}
    # Positive paths form a subbag of reflexive paths. The two known lengths
    # coincide, so the complete projected bags must also agree up to renaming.
    pair = (scope.POSITIVE, scope.REFLEXIVE)
    signatures = [(accepted[k]["typed"], accepted[k]["blank_nodes"]) for k in pair if k in accepted]
    if len(signatures) != 2 or signatures[0] != signatures[1]:
        for key in pair:
            if key in accepted:
                targets[key] = "inclusion_mismatch" if len(signatures) == 2 else "unpaired"
                del accepted[key]
    report = dict(controls=controls, targets=targets, coverage=Counter(targets.values()),
                  blank_nodes={k: r["blank_nodes"] for k, r in accepted.items()})
    return report, {k: r["typed"] for k, r in accepted.items()}


def collect(args):
    plan, cases = registered(args.source)
    args.output.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix="hdt-witness-") as scratch:
        command, runtime = compile_tool(args.tool, Path(scratch), cases, plan)
        files = (args.store, args.index / "receipt.json", args.index / "reverse.foq")
        before = identity(files)
        base, tail = java.graph_args(args.store, args.index)
        args.driver_command = [*command, *base, "mapped", *tail]
        ledger = args.output / "samples.jsonl"
        with ledger.open("x") as stream, session("hdt", "java", args, PairWorker) as worker:
            blocked = False
            for case in cases:
                if blocked and case.key not in plan["controls"]:
                    break
                sample = observe(worker, case)
                print(json.dumps(sample, separators=(",", ":")), file=stream, flush=True)
                if case.key in plan["controls"] and outcome(sample, plan) != "match":
                    blocked = True
        require(before == identity(files), "graph or index changed during collection")
        runtime.update(graph=plan["graph"], index_receipt_sha256=digest(files[1].read_bytes()),
                       samples_sha256=digest(ledger.read_bytes()))
        with (args.output / "runtime.json").open("xb") as stream:
            stream.write(encoded(runtime))


def replay(source, output):
    plan, _ = registered(source)
    raw = (output / "samples.jsonl").read_bytes()
    meta = (output / "runtime.json").read_bytes()
    runtime = parse(meta)
    _, jars = java.dependencies()
    classes = runtime["classes"]
    require(runtime.keys() == {"registration", "engine", "java", "classes", "jars", "syntax", "graph",
                               "index_receipt_sha256", "samples_sha256"}
            and runtime["registration"] == REGISTRATION and runtime["engine"] == ENGINE
            and isinstance(runtime["java"], str) and runtime["java"] and sha(runtime["index_receipt_sha256"])
            and runtime["syntax"] == digest(syntax(plan)) and same(runtime["graph"], plan["graph"])
            and runtime["jars"] == digest(encoded(jars)) and REQUIRED <= classes.keys()
            and all(re.fullmatch(r"[A-Za-z0-9$]+", k) and sha(v) for k, v in classes.items()), "wrong runtime")
    require(raw.endswith(b"\n") and runtime["samples_sha256"] == digest(raw), "incomplete or changed ledger")
    report, answers = summarize([parse(line) for line in raw.splitlines()], plan)
    provenance = dict(registration=REGISTRATION, samples=digest(raw), runtime=digest(meta))
    report.update(format="wdbench-hdt-witness-outcomes-v1", provenance=provenance)
    schedule = manifest(scope.pinned(source), "full")
    document = dict(schedule, **plan["graph"], format="wdbench-hdt-witness-isolated-v1",
                    engine=ENGINE, provenance=provenance, answers=answers, blank_node_check=run.ISOLATED_BNODES,
                    source_by_case={k: "hdt_witness_isolated" for k in answers})
    return report, document


def verify(source, output, *, export=False):
    report, document = replay(source, output)
    for name, doc in (("report.json", report), ("isolated.json", document)):
        path = output / name
        if export:
            with path.open("xb") as stream:
                stream.write(encoded(doc))
        require(path.read_bytes() == encoded(doc), "document differs from ledger")
    receipt = dict(source_commit=document["source_commit"], query_sha256=document["query_sha256"],
                   **run.graph(False), expected_triples=run.TRIPLES, blank_node_check=run.ISOLATED_BNODES)
    actual = run.reference(output / "isolated.json", receipt)
    require(same(actual, document["answers"]) and not receipt["cross_variant"], "incompatible verified answers")
    return report, document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze = commands.add_parser("register")
    syntax_gate = commands.add_parser("syntax", help="compile and check shapes without opening a graph")
    acquire = commands.add_parser("collect")
    audit = commands.add_parser("verify")
    check = commands.add_parser("control", help="replay the sealed prior positive-blank capture")
    check.add_argument("source", type=Path)
    check.add_argument("pairs", type=Path)
    for command in (freeze, syntax_gate, acquire, audit):
        command.add_argument("source", type=Path, help="private checkout with Queries/")
    for command in (acquire, audit):
        command.add_argument("output", type=Path)
    for command in (acquire, syntax_gate):
        command.add_argument("--tool", type=Path, required=True)
    for name in ("store", "index"):
        acquire.add_argument("--" + name, type=Path, required=True)
    acquire.set_defaults(expected_triples=run.TRIPLES, timeout=LIMITS["timeout_s"], startup_timeout=300,
                         grace=LIMITS["grace_s"], max_bytes=LIMITS["max_bytes"])
    args = parser.parse_args()
    if args.command == "control":
        registered(args.source)
        scope.check_pair(args.source, args.pairs)
        return 0
    if args.command == "register":
        sys.stdout.buffer.write(encoded(register(args.source)[0]))
        return 0
    if args.command == "syntax":
        plan, cases = registered(args.source)
        with tempfile.TemporaryDirectory(prefix="witness-syntax-") as folder:
            _, meta = compile_tool(args.tool, Path(folder), cases, plan)
        print(meta["syntax"])
        return 0
    if args.command == "collect":
        collect(args)
    report, _ = verify(args.source, args.output, export=args.command == "collect")
    sys.stdout.buffer.write(encoded(report))
    return 0 if all(s == "match" for s in report["controls"].values()) and set(
        report["targets"].values()) == {"isolated"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
