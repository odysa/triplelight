"""Collect or verify the separately registered mapped ARQ isolated-blank diagnostic."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import tempfile

from . import blank_scope as scope
from docs.vldb.cardinality import java
from audit_pack import LIMITS, encoded, parse, project, require, same, sha, uint
from factor_scope import pinned
import hdt
from prepare import digest, manifest
import reference
import run
from worker import session
from bench.vldb.crj.reference.open import open_check


REGISTRATION = "48546f1ef62982a51fb864d3d4c3cf509110e68af746a79127fdcb8e6a6dae9b"
PLAN = java.RESULTS / "wd-blank-reference/registration.json"
ENGINE = "Apache Jena ARQ 4.3.2 / hdt-jena 3.0.10 / HdtVariant"
CLASS_FILES = {"classes/" + name + ".class" for name in [
    *scope.DRIVERS, "HdtReference$Limit", "HdtReference$Body", "HdtReference$1", "HdtVariant$View"
]}


class MappedJena(reference.Jena):
    def start(self):
        # Clear inherited JVM options for the initial process and every restart.
        super().start(environment=java.environment())


def registered(source):
    raw = PLAN.read_bytes()
    require(digest(raw) == REGISTRATION and encoded(scope.register(source)) == raw, "changed blank registration")
    plan = parse(raw)
    cases = {c.key: c for c in pinned(source)}
    return plan, [cases[k] for k in plan["order"]]


def runtime(args, scratch):
    """Verify both graph files, compile the three pinned sources in a fresh private classpath."""
    java.graph_args(args.store, args.index)
    graph, jars = java.dependencies()
    args.mapping = reference.mapping(java.HARNESS / "variant.json", graph)
    library = (args.tool / "lib").resolve(strict=True)
    hashes = {"lib/" + jar.name: digest(jar.read_bytes()) for jar in library.glob("*.jar")}
    require(same(hashes, jars), "wrong Jena dependency set")
    args.tool = Path(scratch)
    (args.tool / "lib").symlink_to(library, target_is_directory=True)
    classes = args.tool / "classes"
    classes.mkdir()
    java.execute(args.tool, "compile", ["javac", "--release", "17", "-cp", str(library / "*"),
                                       "-d", classes, *scope.SOURCES])
    jdk = subprocess.check_output([args.java, "-version"], text=True, stderr=subprocess.STDOUT,
                                  env=java.environment()).splitlines()[0]
    return dict(graph=graph, registration_sha256=REGISTRATION, engine=ENGINE, java=jdk,
                heap_mib=args.heap_mb, artifacts_sha256=hdt.artifacts(args.tool))


def check_runtime(meta, plan):
    require(meta.keys() == {"registration_sha256", "graph", "engine", "java", "heap_mib", "artifacts_sha256"}
            and isinstance(meta["java"], str) and meta["java"], "incomplete runtime")
    require(same(meta["graph"], plan["graph"]) and meta["registration_sha256"] == REGISTRATION
            and meta["engine"] == ENGINE and uint(meta["heap_mib"], 1), "changed runtime")
    _, jars = java.dependencies()
    artifacts = meta["artifacts_sha256"]
    require(artifacts.keys() == CLASS_FILES | jars.keys() and all(artifacts[k] == v for k, v in jars.items())
            and all(sha(artifacts[k]) for k in CLASS_FILES), "different Jena implementation")


def observe(worker, case, plan):
    sample, body = worker.ask(case.query)
    sample["case"] = case.key
    if body is not None:
        sample.update(run.check_body(body, case.variables, LIMITS["max_rows"], sample["jena_rows"],
                                     run.ISOLATED_BNODES))
        sample["bytes"] = len(body)
        if case.key == scope.OPEN and sample["status"] == "ok":
            # The old HDT oracle uses a different projection-specific digest. Check it independently.
            try:
                sample["open_bag"] = open_check.observed(body, plan["targets"][case.key]["variables"])
            except (KeyError, ValueError):
                sample["open_bag"] = None
    return sample


def outcome(sample, plan):
    """Cross-check a complete answer without admitting any control or size-only proof."""
    key = sample["case"]
    allowed = {"case", "status", "start", "wall_ns", "jena_ns", "jena_rows", "bytes", "aborted",
               "worker_exit", "observed_rows", "typed", "blank_nodes"}
    if key == scope.OPEN:
        allowed.add("open_bag")
    require(sample.keys() <= allowed, "unexpected sample fields")
    if sample["status"] != "ok":
        require("blank_nodes" not in sample and "open_bag" not in sample, "partial blank evidence")
        return sample["status"]
    count = sample.get("blank_nodes", 0)
    require(uint(count) and count <= sample["jena_rows"], "impossible isolated-blank count")
    if key in plan["controls"]:
        return "ok" if not count and same(sample["typed"], plan["controls"][key]) else "control_mismatch"
    target = plan["targets"][key]
    if sample["typed"][0] != target["rows"]:
        return "count_mismatch"
    if not count:
        return "missing_blank"
    if key == scope.OPEN:
        if count != target["bag"]["blank_nodes"] or not same(sample["open_bag"], target["bag"]):
            return "open_mismatch"
    return "ok"


def summarize(plan, selected, samples):
    n = len(plan["controls"])
    require(len(samples) in (n, len(selected)), "partial attempt series")
    # Replay the existing frame contracts, including consecutive worker restarts and no typed partials.
    project(samples, selected[:len(samples)], "jena")
    statuses = {r["case"]: outcome(r, plan) for r in samples}
    controls = {k: statuses[k] for k in plan["controls"]}
    passed = all(v == "ok" for v in controls.values())
    require(passed == (len(samples) == len(selected)), "expected all targets exactly after passing controls")
    targets = {k: statuses.get(k, "unattempted") for k in plan["targets"]}
    answers = {r["case"]: r["typed"] for r in samples[n:] if targets[r["case"]] == "ok"}
    counts = {"all": Counter(targets.values())}
    for key, target in plan["targets"].items():
        counts.setdefault(target["witness"], Counter())[targets[key]] += 1
    return dict(controls=controls, outcomes=targets, coverage=counts, answers=answers,
                source_by_case={k: "jena_hdt_isolated_v1" for k in answers})


def document(source, output):
    plan, selected = registered(source)
    raw = (output / "samples.jsonl").read_bytes()
    require(raw.endswith(b"\n"), "unterminated ledger")
    meta = (output / "runtime.json").read_bytes()
    check_runtime(parse(meta), plan)
    report = summarize(plan, selected, [parse(line) for line in raw.splitlines()])
    provenance = dict(registration=REGISTRATION, samples=digest(raw), runtime=digest(meta),
                      manifest=plan["manifest_sha256"])
    return dict(manifest(pinned(source), "full"), **plan["graph"], **report,
                format="wdbench-blank-reference-v1", engine=ENGINE, provenance=provenance,
                blank_node_check=run.ISOLATED_BNODES, **plan["limits"])


def verify(source, output):
    result = document(source, output)
    path = output / "reference.json"
    require(path.read_bytes() == encoded(result), "reference differs from the attempt ledger")
    receipt = dict(manifest(pinned(source), "full"), **run.graph(False), expected_triples=run.TRIPLES,
                   blank_node_check=run.ISOLATED_BNODES)
    require(same(run.reference(path, receipt), result["answers"]) and not receipt["cross_variant"],
            "runner rejected isolated reference")
    return result


def collect(args):
    plan, selected = registered(args.source)
    args.output.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix="wd-blank-") as folder:
        meta = runtime(args, folder)
        check_runtime(meta, plan)
        (args.output / "runtime.json").write_bytes(encoded(meta))
        with (args.output / "samples.jsonl").open("x") as stream, session(
                "jena", args.java, args, MappedJena) as worker:
            failed_control = False
            for case in selected:
                if failed_control and case.key not in plan["controls"]:
                    break
                sample = observe(worker, case, plan)
                print(json.dumps(sample, separators=(",", ":")), file=stream, flush=True)
                if case.key in plan["controls"] and outcome(sample, plan) != "ok":
                    failed_control = True
    (args.output / "reference.json").write_bytes(encoded(document(args.source, args.output)))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    acquire = commands.add_parser("collect", help="create a fresh private capture")
    replay = commands.add_parser("verify", help="verify an existing capture without Java or the HDT")
    for parser in (acquire, replay):
        parser.add_argument("source", type=Path, help="pinned checkout containing Queries/")
        parser.add_argument("output", type=Path)
    for name in ("store", "index", "tool"):
        acquire.add_argument("--" + name, required=True, type=Path)
    acquire.add_argument("--heap-mb", type=int, default=4096)
    acquire.set_defaults(fixture_triples=None, startup_timeout=300, timeout=LIMITS["timeout_s"],
                         grace=LIMITS["grace_s"], max_rows=LIMITS["max_rows"], max_bytes=LIMITS["max_bytes"])
    args = cli.parse_args()
    if args.command == "collect":
        hdt.validate(cli, args)
        collect(args)
    result = verify(args.source, args.output)
    print(json.dumps(dict(controls=result["controls"], targets=result["coverage"],
                          reference_sha256=digest(encoded(result))), sort_keys=True))
    return 0 if all(v == "ok" for v in result["controls"].values()) else 2


if __name__ == "__main__":
    raise SystemExit(main())
