"""Lock syntax and controls, then recover integer probes in one independent HDT subject pass."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import shutil
import subprocess
import time

from . import packet
from ..cardinality import acquire, java
from ..cardinality.capture import canonical
from ..output_limits import subject_union
from audit_pack import require
from factor_diagnostic import encoded, write
from prepare import digest
from worker import deadline

OUT = java.RESULTS / "wd-wildcard"
PLAN = OUT / "registration.json"
REGISTERED = "91c9c6656c5016da975f5907d64c7e6f2f8596ef9c971faee9b82bdc5f4d3a1e"
LIMITS = dict(memory_mib=768, active_processors=1, scan_seconds=660, preparation_seconds=300,
              free_bytes=(15 << 30) + (64 << 20), margin_seconds=90)


def verify_shapes(probes, rows):
    require(len(probes.queries) == len(rows) and all(r["status"] == "stars" for r in rows),
            "ARQ rejected an input")
    for job in probes.entries:
        for mask, position in enumerate(job.masks):
            entry = rows[position]
            require(entry["centers"] == 1 and entry["arms"] + mask.bit_count() == rows[job.masks[0]]["arms"],
                    "changed center or mandatory promotion")
        for steps in job.tails:
            require(all(rows[i]["centers"] == 1 and rows[i]["arms"] == 0 for i in steps),
                    "continuation predicate must be unconstrained")
    return digest(encoded([[r["status"], r["centers"], r["arms"]] for r in rows]))


def prepare(checkout, tool, folder):
    probes = packet.inputs(checkout)
    primary = acquire.registration()
    version = subprocess.check_output(["java", "-version"], env=java.environment(),
                                      text=True, stderr=subprocess.STDOUT).splitlines()[0]
    require(version == primary["jdk"], "changed JVM")
    command = [*java.compile_java(tool, folder), "HdtSizes"]
    raw = java.execute(folder, "syntax", command, probes.payload())
    _, rows = java.unpack(raw, len(probes.queries), "syntax")
    plan = dict(format="wd-wildcard-v1", source=primary["source"], packet=probes.descriptor(),
                prior=subject_union.RECEIPT, jdk=version, syntax=digest(raw), shapes=verify_shapes(probes, rows),
                java=primary["sources"], dependencies=primary["jars_sha256"], graph=primary["graph"],
                limits=LIMITS)
    return probes, command, plan


def validate(probes, raw, registration):
    require(registration["packet"] == probes.descriptor(), "different input packet")
    graph, rows = java.unpack(raw, len(probes.queries), "scan")
    expected = registration["graph"]
    require(graph["subjects"] == expected["expected_subjects"] and graph["triples"] == expected["expected_triples"]
            and 0 < graph["shared"] <= min(graph["subjects"], graph["objects"])
            and graph["predicates"] > 0 and graph["filters"] > 0
            and graph["legs"] == sum(v["centers"] for v in rows), "unexpected graph counts")
    require(verify_shapes(probes, rows) == registration["shapes"], "changed probe shape")
    values = [r["rows"] for r in rows]
    require(all(values[i] <= graph["triples"] for job in probes.entries for chain in job.tails for i in chain),
            "predicate exceeds graph size")
    estimates = probes.checked(values)
    receipt = dict(plan=digest(encoded(registration)), raw=digest(raw), graph=graph,
                   checked=len(probes.checks), measurements=len(rows), vector=digest(encoded(values)),
                   assignments=len(estimates), bounds=digest(encoded(estimates)))
    return receipt, estimates


def identity(store, index):
    return [(st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns) for file in
            (store, index / "receipt.json", index / "reverse.foq") for st in [file.stat()]]


def acquire_once(options):
    directory = options.private
    journal = directory / "stages.jsonl"
    start = time.monotonic()
    cutoff = datetime.strptime(options.stop, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()

    def stage(label, status):
        with journal.open("ab") as stream:
            stream.write(canonical(dict(stage=label, status=status, elapsed=round(time.monotonic() - start, 3))))

    def guard(seconds):
        require(shutil.disk_usage(directory).free > LIMITS["free_bytes"], "insufficient free space")
        require(cutoff - time.time() > seconds + LIMITS["margin_seconds"], "insufficient acquisition window")

    current = "preparation"
    try:
        stage(current, "start")
        guard(LIMITS["preparation_seconds"] + LIMITS["scan_seconds"])
        probes, command, registration = prepare(options.checkout, options.tool, directory)
        frozen = PLAN.read_bytes()
        require(digest(frozen) == REGISTERED and frozen == encoded(registration), "input differs from preregistration")
        stage(current, "ok")
        current = "files"
        stage(current, "start")
        guard(LIMITS["preparation_seconds"] + LIMITS["scan_seconds"])
        previous = identity(options.store, options.index)
        with deadline(LIMITS["preparation_seconds"]):
            base, suffix = java.graph_args(options.store, options.index)
        stage(current, "ok")
        current = "scan"
        stage(current, "start")
        guard(LIMITS["scan_seconds"])
        raw = java.execute(directory, "scan", [*command, *base, "mapped", *suffix],
                           probes.payload(), LIMITS["scan_seconds"])
        require(previous == identity(options.store, options.index), "source changed during read")
        receipt, _ = validate(probes, raw, registration)
        write(directory / "capture.json", receipt)
        stage(current, "ok")
    except BaseException as error:
        stage(current, type(error).__name__)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("register", "acquire"))
    parser.add_argument("checkout", type=Path)
    parser.add_argument("tool", type=Path)
    parser.add_argument("private", type=Path)
    for name in ("store", "index", "plan"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--stop")
    args = parser.parse_args()
    args.private.mkdir(mode=0o700)
    if args.mode == "register":
        write(args.plan, prepare(args.checkout, args.tool, args.private)[2])
    else:
        acquire_once(args)
