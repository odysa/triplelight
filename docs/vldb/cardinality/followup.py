"""Separate sixfold diagnostic only for the four refused primary measurements."""
import argparse
from collections import Counter
from pathlib import Path
import time

from . import acquire, comparison, java, screen
from .capture import canonical
from audit_pack import parse, require, same
from prepare import digest

INPUT_SHA = "2872d350975cf0ec65c9c0090aaeeb55c43956b01f7c2023c28450014eba6976"
PARENT = "95619ab19207c8c417af3204b0a7f3e39b6fa75340a3cb876f8160ff13397598"
KEYS = ["multiple_bgps/17", "opts/361", "multiple_bgps/604", "opts/349"]
CONTROL = "multiple_bgps/17"
EXPECTED = "9570c0f90ddacdecc7567ccdf601843c07afdf66bc208ca4bafbc554e70737d3"
BUDGETS = {
    "BindingCount.java": [(b"SEARCH_LIMIT = 20_000_000", b"SEARCH_LIMIT = 120_000_000"),
                          (b"VISIT_LIMIT = 150_000_000", b"VISIT_LIMIT = 900_000_000")],
    "HdtSizes.java": [(b"System.nanoTime() + 20_000_000_000L", b"System.nanoTime() + 120_000_000_000L")],
}


def transformed():
    """Only literal bound replacements on hash-verified source files."""
    acquire.registration()
    output = {}
    for name, changes in BUDGETS.items():
        original = (java.SOURCES / name).read_bytes()
        for old, new in changes:
            require(original.count(old) == 1, "changed syntactic bound")
            original = original.replace(old, new)
        output[name] = original
    return output


def plan(primary):
    record = acquire.registration()
    require(digest((primary / "capture.json").read_bytes()) == PARENT, "wrong primary capture")
    checked = screen.inspect(primary)
    require(checked["all_sizes_sha256"] == EXPECTED and screen.conflicts(checked)
            and not checked["disputes"] and not checked["method_differences"], "wrong primary control history")
    _, batch = comparison.collect(primary, record)
    timeout = [k for k, row in batch["join"].items() if row["status"] == "timeout"]
    require(timeout == KEYS and set(timeout) & set(record["controls"]) == {CONTROL}, "different timeout roster")
    limits = {k: record["limits"][k] * 6 for k in ("join_seconds", "join_searches", "join_visits")}
    return dict(format="wd-residual-diagnostic-v1", primary_sha256=PARENT, join=KEYS, control=CONTROL,
                limits=limits, outer_seconds=550, sources={name: digest(raw) for name, raw in transformed().items()})


def validate(raw, details):
    record = dict(joined=details["join"], limits=details["limits"])
    entries = acquire.validate(raw, record, "join")
    require(all(r["status"] in {"count", "timeout", "work", "overflow"} for r in entries.values()),
            "unexpected diagnostic syntax")
    return entries


def capture(source, tool, store, index, directory):
    primary = java.EVIDENCE
    details = plan(primary)
    registration = acquire.registration()
    directory.mkdir()
    journal = directory / "private.jsonl"
    start = time.monotonic()

    def note(stage, **details):
        with journal.open("ab") as f:
            f.write(canonical(dict(stage=stage, elapsed=round(time.monotonic() - start, 3), **details)))

    note("prepare")
    command, _, _ = acquire.setup(source, tool, directory, registration)
    cases = acquire.plan.selected(source)
    payload = acquire.plan.payload(cases, KEYS)
    require(digest(payload) == INPUT_SHA, "unexpected four questions")
    copies = []
    for name, data in transformed().items():
        copy = directory / name
        copy.write_bytes(data)
        copies.append(copy)
    require(command[-1] == "HdtSizes" and command[-3] == "-cp", "unexpected worker command")
    java.execute(directory, "compile_limits",
                 ["javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC", "--release", "17",
                  "-cp", command[-2], "-d", directory / "classes", *copies])
    note("files")
    base, tail = java.graph_args(store, index)
    note("diagnostic")
    raw = java.execute(directory, "diagnostic", [*command, *base, "joins", *tail],
                       payload, details["outer_seconds"])
    entries = validate(raw, details)
    note("closed", statuses=Counter(r["status"] for r in entries.values()))
    with (directory / "diagnostic.json").open("xb") as out:
        out.write(canonical(dict(details, input_sha256=digest(payload), stream_sha256=digest(raw))))


def read(primary, folder, source=None):
    details = plan(primary)
    raw = (folder / "diagnostic.out").read_bytes()
    receipt = parse((folder / "diagnostic.json").read_bytes())
    require(same(receipt, dict(details, input_sha256=INPUT_SHA, stream_sha256=digest(raw))),
            "unexpected diagnostic receipt")
    if source is not None:
        cases = acquire.plan.selected(source)
        require(digest(acquire.plan.payload(cases, KEYS)) == receipt["input_sha256"], "different questions")
    return validate(raw, details)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("source", "tool", "store", "index", "directory"):
        parser.add_argument(field, type=Path)
    capture(**vars(parser.parse_args()))
