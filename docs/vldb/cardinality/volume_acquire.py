"""Run the frozen path schedule with a single mapped numeric HDT, never a WD2 store."""
import argparse
from pathlib import Path
import subprocess
import time

from . import acquire, java, plan, volume_io, volume_plan
from .capture import canonical
from audit_pack import parse, require, same
from prepare import digest

PIN = "7426c43cd8ca76abb58205c8af086bbb3cef997400d7b3147d044337f010e7c8"


def registration():
    raw = (volume_io.EVIDENCE / "registration.json").read_bytes()
    require(digest(raw) == PIN, "changed path registration")
    record = parse(raw)
    direct = acquire.registration()
    require(record["format"] == "wd-path-volume-plan-v1" and record["dependency"] == acquire.PIN
            and record["manifest"] == direct["manifest"] and record["jdk"] == direct["jdk"]
            and record["java_sha256"] == volume_io.commitments()
            and same(record["limits"], volume_io.LIMITS), "path worker or dependency changed")
    syntax = record["syntax"]
    require(set(syntax) == set(volume_plan.PATHS), "different syntax corpus")
    expected = volume_plan.cohort(syntax)
    require(all(same(v, record[k]) for k, v in expected.items()), "changed path schedule")
    return record


def setup(source, tool, directory, record):
    require(volume_io.version() == record["jdk"], "different Java runtime")
    cases = volume_plan.selected(source)
    full = plan.payload(cases, volume_plan.PATHS)
    payload = plan.payload(cases, record["roster"])
    require(digest(full) == record["all_input_sha256"]
            and digest(payload) == record["selected_input_sha256"], "changed path text")
    runtime = volume_io.compile_volume(tool, directory)
    command = [*runtime, "HdtVolume"]
    syntax = java.execute(directory, "syntax", command, full)
    require(digest(syntax) == record["syntax_sha256"]
            and same(volume_io.shapes(syntax, volume_plan.PATHS), record["syntax"]), "changed path plan")
    return command, payload


def validate(raw, record):
    expected = acquire.registration()["graph"]
    graph, rows = volume_io.decode(raw, record["roster"], record["syntax"])
    require(graph["subjects"] == expected["expected_subjects"]
            and graph["triples"] == expected["expected_triples"] and graph["shared"] > 0,
            "unexpected path graph")
    return graph, rows


def run(args):
    directory = args.output
    directory.mkdir()
    start = time.monotonic()

    def note(stage, state, **data):
        with (directory / "private.jsonl").open("ab") as f:
            f.write(canonical(dict(stage=stage, state=state, elapsed=round(time.monotonic() - start, 3), **data)))

    note("prepare", "start")
    record = registration()
    command, payload = setup(args.source, args.tool, directory, record)
    note("prepare", "ok")
    note("files", "start")
    base, tail = java.graph_args(args.store, args.index)
    note("files", "ok")
    stage = "paths"
    note(stage, "start")
    try:
        raw = java.execute(directory, stage, [*command, *base, "mapped", *tail], payload,
                           timeout=record["limits"]["process_seconds"])
        graph, rows = validate(raw, record)
    except (ValueError, subprocess.TimeoutExpired) as exc:
        note(stage, "failed", error=type(exc).__name__)
        raise
    note(stage, "ok", records=len(rows), counts=sum(x["rows"] is not None for x in rows))
    with (directory / "capture.json").open("xb") as f:
        f.write(canonical(dict(plan=PIN, graph=graph, paths_sha256=digest(raw))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "tool", "store", "index", "output"):
        parser.add_argument(name, type=Path)
    run(parser.parse_args())
