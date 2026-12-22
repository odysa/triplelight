"""Pin an independent typed comparison and retain every refusal and control disagreement."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import shutil
import time

from ..cardinality import acquire, java, volume_io
from ..cardinality.capture import canonical
from . import packet, runner, terms
from audit_pack import parse, require
from factor_diagnostic import encoded, write
from prepare import digest
from worker import deadline

PLAN = runner.OUTPUT / "bindings-plan.json"
PIN = "3e606275069cfe932525052b71fe32d787b90ea7d4a0b69bd4dcf8d9b8153eeb"
LIMITS = dict(columns=16, rows=2048, output_per_query=8388608, work_seconds=12, heap_mib=1280,
              query_phase_seconds=300, process_seconds=360, verify_seconds=300, margin_seconds=60,
              free_bytes=(15 << 30) + (64 << 20))


def register(checkout, tool, folder):
    jobs, controls, primary = packet.choose(checkout)
    prior = acquire.registration()
    require(volume_io.version() == prior["jdk"], "different Java runtime")
    runtime = runner.compile_runner(tool, folder)
    require(runtime.count("-Xmx1280m") == 1, "changed Java heap")
    sources = {str(p.relative_to(java.BENCH)): digest(p.read_bytes()) for p in [*java.source_files(), *runner.files()]}
    graph, jars = java.dependencies()
    require(graph == prior["graph"] and digest(canonical(jars)) == prior["jars_sha256"], "changed HDT dependencies")
    record = dict(format="wd-typed-anchors-v1", packet=packet.describe(jobs, controls, primary),
                  syntax=runner.syntax(folder, runtime, jobs), graph=graph, java=sources,
                  dependencies=prior["jars_sha256"], jdk=prior["jdk"], limits=LIMITS)
    return record, runtime, jobs


def identity(store, index):
    return [(st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns) for file in
            (store, index / "receipt.json", index / "reverse.foq") for st in [file.stat()]]


def check_plan(raw):
    require(digest(raw) == PIN and PLAN.read_bytes() == raw, "changed typed registration")


def acquire_once(opts, runtime, jobs):
    end = datetime.strptime(opts.stop, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    stages = opts.private / "stages.jsonl"

    def event(name, status):
        with stages.open("ab") as out:
            out.write(canonical(dict(stage=name, state=status)))

    def guard(seconds):
        require(shutil.disk_usage(opts.private).free > LIMITS["free_bytes"], "free space guard")
        require(end - time.time() > seconds + LIMITS["margin_seconds"], "insufficient typed reference window")

    stage = "files"
    try:
        event(stage, "start")
        guard(LIMITS["verify_seconds"] + LIMITS["process_seconds"])
        before = identity(opts.store, opts.index)
        with deadline(LIMITS["verify_seconds"]):
            base, suffix = java.graph_args(opts.store, opts.index)
        event(stage, "ok")
        stage = "typed"
        event(stage, "start")
        guard(LIMITS["process_seconds"])
        java.execute(opts.private, stage, [*runtime, "HdtBindings", *base, "mapped", *suffix],
                     packet.packet(jobs), timeout=LIMITS["process_seconds"])
        require(identity(opts.store, opts.index) == before, "graph changed")
        event(stage, "ok")
    except BaseException as error:
        event(stage, type(error).__name__)
        raise


def grade(jobs, controls, primary, entries):
    require(list(jobs) == [*controls, *primary] and set(controls).isdisjoint(primary), "overlapping groups")
    labels, failed, targets = Counter(), Counter(), []
    for key, result in zip(jobs, entries, strict=True):
        status = result["status"]
        labels[status] += 1
        if key in controls:
            if status != "typed":
                failed["control_" + status] += 1
            elif [result["rows"], result["sha256"]] != controls[key]:
                failed["control_disagreement"] += 1
            continue
        if "rows" in result and result["rows"] != primary[key]:
            failed["length_disagreement"] += 1
        targets.append(result)
    return dict(assigned=len(jobs), checked=len(controls), states=labels, conflicts=failed, targets=targets,
                answers=digest(encoded(entries)))


def summarize(checkout, folder):
    jobs, controls, primary = packet.choose(checkout)
    raw = PLAN.read_bytes()
    check_plan(raw)
    plan = parse(raw)
    require(plan["packet"] == packet.describe(jobs, controls, primary), "changed reference assignments")
    transcript = (folder / "typed.out").read_bytes()
    require(digest((folder / "syntax.out").read_bytes()) == plan["syntax"], "changed Java plans")
    graph, answers = terms.decode(transcript, [sorted(query.variables) for query in jobs.values()])
    require(graph["subjects"] == plan["graph"]["expected_subjects"]
            and graph["triples"] == plan["graph"]["expected_triples"], "changed mapped graph")
    record = grade(jobs, controls, primary, answers)
    return dict(plan=PIN, graph=graph, raw=digest(transcript), **record)


def accepted(checkout, record):
    """Exact controls are compulsory. Incomplete targets retain a status and contribute no hash."""
    jobs, controls, primary = packet.choose(checkout)
    check_plan(PLAN.read_bytes())
    require(record["plan"] == PIN and record["assigned"] == len(jobs) and record["checked"] == len(controls)
            and not record["conflicts"], "typed gate closed")
    result = {}
    for (key, n), row in zip(primary.items(), record["targets"], strict=True):
        if row["status"] in ("typed", "renamed"):
            require(row["rows"] == n, "unexpected typed length")
            result[key] = row
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("register", "acquire", "review"))
    for field in ("checkout", "private", "output"):
        parser.add_argument(field, type=Path)
    for field in ("tool", "store", "index"):
        parser.add_argument("--" + field, type=Path)
    parser.add_argument("--stop")
    args = parser.parse_args()
    if args.mode != "review":
        args.private.mkdir(mode=0o700)
        plan, runtime, jobs = register(args.checkout, args.tool, args.private)
        if args.mode == "register":
            write(args.output, plan)
            raise SystemExit(0)
        check_plan(encoded(plan))
        acquire_once(args, runtime, jobs)
    record = summarize(args.checkout, args.private)
    write(args.output, record)
    print("Accepted projected multisets", len(accepted(args.checkout, record)))
