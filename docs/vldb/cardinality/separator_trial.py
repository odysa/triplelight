"""Acquire both independently bounded arms on one HDT and FOQ mapping."""
import argparse
from pathlib import Path
import time

from . import acquire, java, separator, separator_plan
from .capture import canonical
from audit_pack import parse, require, same
from prepare import digest

PIN = "bb46e084c194a9fa4b6a657d28db3e3be527082043f86272df9bdc9bb3a56f89"


def registration():
    raw = (separator.EVIDENCE / "registration.json").read_bytes()
    require(digest(raw) == PIN, "unexpected separator registration")
    record = parse(raw)
    require(record["prior_plan"] == acquire.PIN and record["sources"] == separator.sources()
            and same(record["limits"], separator.LIMITS), "unregistered code, assignment or limits")
    assignments = separator.cohort()
    require(all(same(record[k], v) for k, v in assignments.items()), "changed coverage")
    return record


def validate(raw, record):
    entries = separator.unpack(raw, record["assignment"])
    for key, pair in entries.items():
        shape = record["shapes"][key][0]
        for row in pair.values():
            if shape == "parsed":
                require(row["status"] in separator.FAILED | {"count"}, "unexplained refusal")
            else:
                require(row["status"] == shape, "unstable syntax refusal")
    return entries


def capture(source, tool, store, index, directory):
    directory.mkdir()
    record = registration()
    started = time.monotonic()
    journal = directory / "private.jsonl"

    def note(stage, **details):
        with journal.open("ab") as out:
            out.write(canonical(dict(stage=stage, elapsed=round(time.monotonic() - started, 3), **details)))

    note("prepare")
    command, payload, active = separator_plan.build(source, tool, directory)
    require(same(active, record), "different live preparation")
    note("files")
    prefix, tail = java.graph_args(store, index)
    note("measure")
    raw = java.execute(directory, "residual", [*command, *prefix, "mapped", *tail],
                       payload, record["limits"]["seconds"])
    rows = validate(raw, record)
    note("validated", cases=len(rows), sha256=digest(raw))
    with (directory / "capture.json").open("xb") as out:
        out.write(canonical(dict(plan=PIN, stream_sha256=digest(raw))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for label in ("source", "tool", "store", "index", "directory"):
        parser.add_argument(label, type=Path)
    capture(**vars(parser.parse_args()))
