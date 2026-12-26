"""Check original two-column anchored paths on a verified mapped HDT."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys
import tempfile

from . import hdt_pairs_scope as scope
from docs.vldb.anchors.terms import term
from docs.vldb.cardinality import java, volume_io
from audit_pack import LIMITS, encoded, fingerprint, parse, require, same, sha, uint
from prepare import digest, manifest
import run
from worker import PIPE_STATUSES, Worker, session

PLAN = java.RESULTS / "wd-hdt-pairs/registration.json"
REGISTRATION = "412cc3c39feadcd16bef31ecdcd797fa371e6ea1500cab2766bdc677723246ed"
ENGINE = "HdtPairs / hdt-java 3.0.10 / ARQ 4.3.2 syntax / derived-55-v1"
FILES = ("samples.jsonl", "runtime.json")
FAILURES = (PIPE_STATUSES - {"ok"}) | {"transport_error", "client_timeout", "invalid_answer", "unsupported_bnode"}


def registered(source):
    plan, cases = scope.register(source)
    raw = PLAN.read_bytes()
    require(digest(raw) == REGISTRATION and raw == encoded(plan), "changed HDT pair registration")
    return plan, cases


def compile_tool(tool, directory, cases, plan):
    """A graph-free syntax check over the exact six unmodified SELECTs."""
    _, jars = java.dependencies()
    library = (tool / "lib").resolve(strict=True)
    actual = {"lib/" + jar.name: digest(jar.read_bytes()) for jar in sorted(library.glob("*.jar"))}
    require(same(actual, jars), "wrong Java dependency set")
    classes = directory / "classes"
    classes.mkdir()
    cp = str(library / "*")
    java.execute(directory, "compile", ["javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC",
                                       "--release", "17", "-cp", cp, "-d", classes, *scope.SOURCES])
    hashes = {p.name: digest(p.read_bytes()) for p in sorted(classes.glob("*.class"))}
    require("HdtPairs.class" in hashes, "incomplete build")
    payload = b"".join(c.query + b"\n" for c in cases)
    command = ["java", "-XX:ActiveProcessorCount=2", "-XX:+ExitOnOutOfMemoryError", "-Xmx4096m",
               f"-Djava.io.tmpdir={directory}", f"-XX:ErrorFile={directory}/jvm-%p.log",
               "-cp", str(classes) + os.pathsep + cp, "HdtPairs"]
    result = java.execute(directory, "syntax", command, payload)
    require(result.decode("ascii").splitlines() == [plan["syntax"][c.key] for c in cases],
            "unexpected HDT path plan")
    return command, dict(registration=REGISTRATION, engine=ENGINE, java=volume_io.version(),
                         classes=hashes, jars=digest(encoded(jars)), syntax=digest(result))


class PairWorker(Worker):
    def pipe_command(self):
        return self.args.driver_command

    def start(self):
        super().start(environment=java.environment())


def decode(raw, n):
    """Two complete RDF terms per projected occurrence. Blank identity is scoped to this answer."""
    require(uint(n) and n <= LIMITS["max_rows"] and raw.endswith(b"\n")
            and 0 < len(raw) <= LIMITS["max_bytes"], "truncated or oversized response")
    lines = raw.decode("ascii").splitlines() if n else []
    require(len(lines) == n and (n or raw == b"\n"), "wrong frame length")
    names = ["x1", "x2"]
    rows = [dict(zip(names, map(term, line.split(" ")), strict=True)) for line in lines]
    document = dict(head=dict(vars=names), results=dict(bindings=rows))
    body = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode()
    if len(body) > LIMITS["max_bytes"]:
        return dict(status="oversized_bytes")
    checked = run.check_body(body, set(names), LIMITS["max_rows"], n, run.ISOLATED_BNODES)
    return dict(checked, json_bytes=len(body))


def observe(worker, case):
    sample, body = worker.ask(case.query)
    sample["case"] = case.key
    if body is not None:
        sample.update(wire_bytes=len(body))
        try:
            sample.update(decode(body, sample["hdt_rows"]))
        except (ValueError, TypeError, KeyError):
            sample["status"] = "invalid_answer"
    return sample


def outcome(row, plan):
    case, status = row["case"], row["status"]
    require(row.keys() <= {"case", "status", "start", "hdt_ns", "hdt_rows", "wall_ns", "wire_bytes",
                           "json_bytes", "typed", "blank_nodes", "aborted", "worker_exit"}, "unexpected fields")
    require(uint(row["wall_ns"]) and isinstance(row.get("aborted", False), bool), "invalid transport")
    if status != "ok":
        require(status in FAILURES and "typed" not in row and "blank_nodes" not in row, "partial claim")
        return status
    require(not row.get("aborted") and "worker_exit" not in row and uint(row["hdt_ns"])
            and row["hdt_ns"] <= LIMITS["timeout_s"] * 10**9, "incomplete response")
    require(all(uint(row[f], 1) and row[f] <= LIMITS["max_bytes"] for f in ("wire_bytes", "json_bytes")),
            "response exceeds limits")
    bag = row["typed"]
    count = row.get("blank_nodes", 0)
    require(fingerprint(bag) and uint(row["hdt_rows"]) and row["hdt_rows"] == bag[0]
            and uint(count) and count <= bag[0], "invalid typed length")
    if case in plan["controls"]:
        return "match" if not count and same(bag, plan["controls"][case]) else "control_mismatch"
    if not count and plan["targets"][case]["stratum"] == "blank":
        return "missing_blank"
    return "isolated" if count else "ordinary"


def summarize(rows, plan):
    n = len(plan["controls"])
    require(len(rows) in (n, len(plan["order"])), "partial ledger")
    statuses = {}
    answers = {"ordinary": {}, "isolated": {}}
    start = 1
    for key, row in zip(plan["order"][:len(rows)], rows, strict=True):
        require(key == row["case"] and uint(row["start"]) and row["start"] == start, "unexpected assignment")
        statuses[key] = outcome(row, plan)
        if statuses[key] in answers:
            answers[statuses[key]][key] = row["typed"]
        start += int(row.get("aborted", False))
    controls = {k: statuses[k] for k in plan["controls"]}
    require(all(s == "match" for s in controls.values()) == (len(rows) == len(plan["order"])),
            "attempts after control failure or missing targets")
    targets = {k: statuses.get(k, "unattempted") for k in plan["targets"]}
    coverage = {"all": Counter(targets.values())}
    for k, meta in plan["targets"].items():
        coverage.setdefault(meta["stratum"], Counter())[targets[k]] += 1
    return dict(controls=controls, targets=targets, coverage=coverage), answers


def collect(args, plan, cases):
    args.output.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix="hdt-pairs-") as scratch:
        command, runtime = compile_tool(args.tool, Path(scratch), cases, plan)
        files = (args.store, args.index / "receipt.json", args.index / "reverse.foq")
        before = identity(files)
        base, tail = java.graph_args(args.store, args.index)
        args.driver_command = [*command, *base, "mapped", *tail]
        runtime["graph"] = plan["graph"]
        (args.output / "runtime.json").write_bytes(encoded(runtime))
        with (args.output / "samples.jsonl").open("x") as stream, session(
                "hdt", "java", args, PairWorker) as worker:
            blocked = False
            for case in cases:
                if blocked and case.key not in plan["controls"]:
                    break
                sample = observe(worker, case)
                print(json.dumps(sample, separators=(",", ":")), file=stream, flush=True)
                if case.key in plan["controls"] and outcome(sample, plan) != "match":
                    blocked = True
        require(before == identity(files), "source or index changed during collection")


def identity(files):
    return [(s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns) for p in files for s in [p.stat()]]


def replay(source, output, plan):
    raw, meta = [(output / name).read_bytes() for name in FILES]
    runtime = parse(meta)
    _, jars = java.dependencies()
    syntax = "".join(plan["syntax"][k] + "\n" for k in plan["order"])
    require(runtime["registration"] == REGISTRATION and runtime["engine"] == ENGINE
            and runtime["syntax"] == digest(syntax.encode()) and same(runtime["graph"], plan["graph"])
            and runtime["jars"] == digest(encoded(jars)) and "HdtPairs.class" in runtime["classes"]
            and all(sha(v) for v in runtime["classes"].values()), "wrong engine or graph")
    require(raw.endswith(b"\n"), "unterminated ledger")
    report, groups = summarize([parse(line) for line in raw.splitlines()], plan)
    provenance = dict(registration=REGISTRATION, samples=digest(raw), runtime=digest(meta))
    report.update(format="wdbench-hdt-pairs-outcomes-v1", provenance=provenance)
    schedule = manifest(scope.primary.pinned(source), "full")
    outputs = {}
    for label, answers in groups.items():
        # A named answer and an answer requiring blank renaming are intentionally disjoint.
        document = dict(schedule, **plan["graph"], format="wdbench-hdt-pairs-" + label + "-v1",
                        engine=ENGINE, provenance=provenance, answers=answers,
                        source_by_case={k: "hdt_pairs_" + label for k in answers})
        if label == "isolated":
            document.update(blank_node_check=run.ISOLATED_BNODES)
        outputs[label] = document
    return report, outputs


def verify(source, output, *, export=False):
    plan, _ = registered(source)
    report, documents = replay(source, output, plan)
    for label, doc in [*documents.items(), ("report", report)]:
        path = output / (label + ".json")
        if export:
            with path.open("xb") as out:
                out.write(encoded(doc))
        require(path.read_bytes() == encoded(doc), "document differs from ledger")
        if label != "report":
            receipt = dict(source_commit=doc["source_commit"], query_sha256=doc["query_sha256"],
                           **run.graph(False), expected_triples=run.TRIPLES)
            if label == "isolated":
                receipt.update(blank_node_check=run.ISOLATED_BNODES)
            require(same(run.reference(path, receipt), doc["answers"]) and not receipt["cross_variant"],
                    "incompatible verified answers")
    return report, documents


def export_capture(source, capture, output):
    """Recover a complete, already collected transcript in a new directory. Never modify the source."""
    plan, _ = registered(source)
    report, _ = replay(source, capture, plan)
    output.mkdir(mode=0o700)
    for name in FILES:
        raw = (capture / name).read_bytes()
        require(digest(raw) == report["provenance"][name.split(".")[0]], "capture changed during export")
        with (output / name).open("xb") as stream:
            stream.write(raw)
    return verify(source, output, export=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze = commands.add_parser("register")
    syntax = commands.add_parser("syntax", help="compile and validate query shapes without any graph access")
    acquire = commands.add_parser("collect")
    audit = commands.add_parser("verify")
    export = commands.add_parser("export", help="replay complete records into a fresh directory")
    for command in (freeze, syntax, acquire, audit, export):
        command.add_argument("source", type=Path, help="private checkout with Queries/")
    export.add_argument("capture", type=Path)
    for command in (acquire, audit, export):
        command.add_argument("output", type=Path)
    for command in (acquire, syntax):
        command.add_argument("--tool", type=Path, required=True)
    for name in ("store", "index"):
        acquire.add_argument("--" + name, type=Path, required=True)
    acquire.set_defaults(expected_triples=run.TRIPLES, timeout=LIMITS["timeout_s"], startup_timeout=300,
                         grace=LIMITS["grace_s"], max_bytes=LIMITS["max_bytes"])
    args = parser.parse_args()
    if args.command == "register":
        sys.stdout.buffer.write(encoded(scope.register(args.source)[0]))
        return 0
    if args.command in {"collect", "syntax"}:
        plan, cases = registered(args.source)
        if args.command == "syntax":
            with tempfile.TemporaryDirectory(prefix="pairs-syntax-") as folder:
                _, meta = compile_tool(args.tool, Path(folder), cases, plan)
            print(meta["syntax"])
            return 0
        collect(args, plan, cases)
    if args.command == "export":
        report, _ = export_capture(args.source, args.capture, args.output)
    else:
        report, _ = verify(args.source, args.output, export=args.command == "collect")
    sys.stdout.buffer.write(encoded(report))
    return 0 if all(s == "match" for s in report["controls"].values()) else 2


if __name__ == "__main__":
    raise SystemExit(main())
