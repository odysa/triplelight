"""Acquire single-pass and bounded residual count records. Do not run TripleLight."""
import argparse
from pathlib import Path
import subprocess
import time

from . import java, plan
from .capture import canonical
from audit_pack import parse, require, same
from prepare import digest

PIN = "348243dee5081d8704251a0f13b029e0140748905dfb615ca3a2bc3b8e579c89"


def registration():
    raw = (java.EVIDENCE / "registration.json").read_bytes()
    require(digest(raw) == PIN, "unexpected count registration")
    record = parse(raw)
    graph, libraries = java.dependencies()
    require(same(graph, record["graph"]) and record["jars_sha256"] == digest(canonical(libraries))
            and record["sources"] == java.source_hashes(), "unregistered sources or libraries")
    require(record["observation_sha256"] == plan.CAPTURE and set(record["shapes"]) == set(plan.DIRECT)
            and record["source"] == plan.REVISION, "unregistered selection")
    return record


def setup(source, tool, directory, record):
    cases = plan.selected(source)
    complete, extension = (plan.payload(cases, keys) for keys in (plan.DIRECT, record["joined"]))
    require(digest(complete) == record["all_input_sha256"]
            and digest(extension) == record["fallback_input_sha256"], "unexpected input")
    version = subprocess.check_output(["java", "-version"], env=java.environment(),
                                      text=True, stderr=subprocess.STDOUT).splitlines()[0]
    require(version == record["jdk"], "different Java runtime")
    command = java.compile_java(tool, directory)
    runtime = java.execute(directory, "syntax", [*command, "HdtSizes"], complete)
    require(digest(runtime) == record["syntax_sha256"], "different ARQ syntax")
    return [*command, "HdtSizes"], complete, extension


def validate(raw, record, mode):
    keys = plan.DIRECT if mode == "scan" else record["joined"]
    graph, rows = java.unpack(raw, len(keys), mode)
    if mode == "scan":
        expected = record["graph"]
        require(graph["subjects"] == expected["expected_subjects"] and graph["triples"] == expected["expected_triples"]
                and 0 < graph["shared"] <= min(graph["subjects"], graph["objects"])
                and graph["predicates"] > 0 and graph["filters"] > 0
                and graph["legs"] == sum(v[1] for v in record["shapes"].values()), "wrong graph or plan counts")
        for key, row in zip(keys, rows, strict=True):
            require([row["status"], row["centers"], row["arms"]] == record["shapes"][key], "changed scan shape")
    else:
        limits = record["limits"]
        for row in rows:
            metrics = row["activity"]
            require(metrics["folded"] <= metrics["visits"], "impossible visit count")
            if row["status"] == "count":
                require(metrics["visits"] <= limits["join_visits"]
                        and metrics["searches"] <= limits["join_searches"], "over-budget result")
    return dict(zip(keys, rows, strict=True))


def run(args):
    directory = args.output
    directory.mkdir()
    record = registration()
    start = time.monotonic()
    journal = directory / "private.jsonl"

    def note(stage, state, **data):
        with journal.open("ab") as f:
            f.write(canonical(dict(stage=stage, state=state, elapsed=round(time.monotonic() - start, 3), **data)))

    note("prepare", "start")
    command, complete, extension = setup(args.source, args.tool, directory, record)
    note("prepare", "ok")
    note("files", "start")
    base, tail = java.graph_args(args.store, args.index)
    note("files", "ok")
    stages = [
        ("scan", "mapped", complete, record["limits"]["scan_seconds"]),
        ("join", "joins", extension, record["limits"]["probe_seconds"]),
    ]
    failed = []
    for label, mode, queries, timeout in stages:
        note(label, "start")
        try:
            raw = java.execute(directory, label, [*command, *base, mode, *tail], queries, timeout)
            items = validate(raw, record, label)
            note(label, "ok", records=len(items), sha256=digest(raw),
                 counts=sum(x["rows"] is not None for x in items.values()))
        except (ValueError, subprocess.TimeoutExpired) as exc:
            note(label, "failed", error=type(exc).__name__)
            failed.append(label)
    require(not failed, f"retain all diagnostics, failed stages {failed}")
    with (directory / "capture.json").open("xb") as f:
        f.write(canonical(dict(plan=PIN, stages={name: digest((directory / f"{name}.out").read_bytes())
                                                for name in ("scan", "join")})))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "tool", "store", "index", "output"):
        parser.add_argument(name, type=Path)
    run(parser.parse_args())
