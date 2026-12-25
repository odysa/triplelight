"""Authenticate the graph and Java scan separately from all native product measurements."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import shutil
import time

from . import independent, selection
from ..cardinality import acquire, java, volume_io
from ..cardinality.capture import canonical
from factor_diagnostic import encoded, write
from factor_scope import digest, require
from worker import deadline

OUT = java.RESULTS / "wd-chain-product"
PLAN = OUT / "reference-plan.json"
SOURCES = java.SOURCES.parent / "branches"
PROCESS = dict(heap_mib=1280, processors=1, seconds=555, verify=180, margin=30, free=(15 << 30) + (64 << 20))


def files():
    return [volume_io.SOURCES / "VolumeMeter.java", *sorted(SOURCES.glob("*.java"))]


def compile_runner(tool, folder):
    runtime = java.compile_java(tool, folder)
    java.execute(folder, "compile_product",
                 ["javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC", "--release", "17",
                  "-cp", runtime[-1], "-d", folder / "classes", *files()])
    require(runtime.count("-Xmx768m") == 1)
    return ["-Xmx1280m" if arg == "-Xmx768m" else arg for arg in runtime]


def syntax(jobs):
    lines = [f"S {i} {job.branches} {job.leaves}\n" for i, job in enumerate(jobs)]
    return ("".join(lines) + f"E {len(jobs)}\n").encode()


def registration(jobs, signed, refs, tails):
    prior = acquire.registration()
    graph, jars = java.dependencies()
    require(graph == prior["graph"] and digest(canonical(jars)) == prior["jars_sha256"])
    sources = {str(p.relative_to(java.BENCH)): digest(p.read_bytes()) for p in [*java.source_files(), *files()]}
    return dict(protocol="independent-branch-coefficients-v1", cohort=selection.summary(jobs, signed, refs, tails),
                java=sources, graph=graph, dependencies=prior["jars_sha256"], jdk=prior["jdk"],
                limits=independent.LIMITS, process=PROCESS, syntax=digest(syntax(jobs)))


def probe(opts, jobs, record):
    folder = opts.private
    folder.mkdir(mode=0o700)
    require(record["jdk"] == volume_io.version())
    runtime = compile_runner(opts.tool, folder)
    raw = java.execute(folder, "syntax", [*runtime, "HdtBranchSizes"], selection.payload(jobs))
    require(syntax(jobs) == raw)
    return runtime


def acquire_once(opts, runtime, jobs):
    end = datetime.strptime(opts.stop, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()

    def check(seconds):
        require(shutil.disk_usage(opts.private).free > PROCESS["free"])
        require(end - time.time() > seconds + PROCESS["margin"])

    def event(stage, state):
        with (opts.private / "stages.jsonl").open("ab") as file:
            file.write(canonical(dict(stage=stage, state=state)))

    def identity():
        return [(s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns) for p in
                (opts.store, opts.index / "receipt.json", opts.index / "reverse.foq") for s in [p.stat()]]

    stage = "authenticate"
    try:
        check(PROCESS["verify"] + PROCESS["seconds"])
        event(stage, "start")
        before = identity()
        with deadline(PROCESS["verify"]):
            base, suffix = java.graph_args(opts.store, opts.index)
        event(stage, "ok")
        stage = "coefficients"
        event(stage, "start")
        check(PROCESS["seconds"])
        java.execute(opts.private, stage, [*runtime, "HdtBranchSizes", *base, "mapped", *suffix],
                     selection.payload(jobs), timeout=PROCESS["seconds"])
        require(identity() == before)
        event(stage, "ok")
    except BaseException as error:
        event(stage, type(error).__name__)
        raise


def reconcile(folder, jobs, signed, refs, tails):
    require((folder / "syntax.out").read_bytes() == syntax(jobs))
    complete = b"".join(canonical(dict(stage=name, state=s)) for name in ("authenticate", "coefficients")
                        for s in ("start", "ok"))
    require((folder / "stages.jsonl").read_bytes() == complete)
    raw = (folder / "coefficients.out").read_bytes()
    answers = independent.decode(raw, jobs, refs, tails, signed["projection"]["graph"])
    report = independent.aggregate(jobs, answers)
    calibrated = sum(answers[j.key].count == refs[j.key].lower == refs[j.key].upper
                     for j in jobs if j.stage == "controls")
    targets = [dict(status=answers[j.key].status, value=answers[j.key].count, prior_bits=[
        refs[j.key].lower.bit_length(), refs[j.key].upper.bit_length()]) for j in jobs if j.stage == "multiple"]
    audit = dict(registration=digest(PLAN.read_bytes()), raw=digest(raw), stages=digest(complete), targets=targets,
                 controls=calibrated, **report)
    return audit, answers


def checked(checkout, prior, folder):
    batch = selection.roster(checkout, prior)
    require(PLAN.read_bytes() == encoded(registration(*batch)))
    return reconcile(folder, *batch)


def certified(report, answers):
    """Only fully calibrated runs may export any new exact size."""
    require(report["controls"] == 4)
    return {key: row.count for key, row in answers.items() if row.status == "complete"}


def run(args):
    batch = selection.roster(args.checkout, args.marginals)
    jobs = batch[0]
    record = registration(*batch)
    if args.mode == "register":
        write(args.output, record)
        return
    require(PLAN.read_bytes() == encoded(record))
    if args.mode in ("syntax", "acquire"):
        runtime = probe(args, jobs, record)
        if args.mode == "syntax":
            write(args.output, record)
            return
        acquire_once(args, runtime, jobs)
    report, answers = reconcile(args.private, *batch)
    write(args.output, report)
    print("Calibrated counts", len(certified(report, answers)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("register", "syntax", "acquire", "review"))
    for field in ("checkout", "marginals", "output"):
        parser.add_argument(field, type=Path)
    for field in ("tool", "store", "index", "private"):
        parser.add_argument("--" + field, type=Path)
    parser.add_argument("--stop")
    run(parser.parse_args())
