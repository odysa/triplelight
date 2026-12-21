"""Two first-edge ablations restricted to the sole timed-out independent count control."""
import argparse
from pathlib import Path
import time

from . import acquire, followup, java
from .capture import canonical
from audit_pack import parse, require, same
from factor_scope import parse as parse_direct
from prepare import digest

INPUT_SHA = "16fbb2d4acc9a8cd06bc9e927bf5656a8e7a3cc1f9e5d0c93efb58ab9dfcee3c"
SHAPE = [(0, 1, 2), (3, 1, 4), (0, 5, 3), (0, 6, 7), (3, 6, 7), (4, 8, 2)]
ORDER = {"class_link": 2, "leaf_link": 5}
LIMITS = dict(join_seconds=180, join_searches=180_000_000, join_visits=1_350_000_000)
OUTER = 420
EDITS = {
    "BindingCount.java": (
        ("SEARCH_LIMIT = 20_000_000", "SEARCH_LIMIT = 180_000_000"),
        ("VISIT_LIMIT = 150_000_000", "VISIT_LIMIT = 1_350_000_000"),
        ("BindingCount(HDT graph, long stop) {",
         "private final int driver;\n\n    BindingCount(HDT graph, long stop, int driver) {\n"
         "        this.driver = driver;"),
        ("            plan.add(best);", "            if (plan.isEmpty()) best = remaining.get(driver);\n"
         "            plan.add(best);")),
    "HdtSizes.java": (
        ("new BindingCount(graph, System.nanoTime() + 20_000_000_000L)",
         "new BindingCount(graph, System.nanoTime() + 180_000_000_000L, n == 0 ? 2 : 5)"),),
}


def transformed():
    acquire.registration()
    copies = {}
    for name, changes in EDITS.items():
        raw = (java.SOURCES / name).read_bytes()
        for old, new in changes:
            require(raw.count(old.encode()) == 1, "changed registered source")
            raw = raw.replace(old.encode(), new.encode())
        copies[name] = raw
    return copies


def questions(source):
    cases = acquire.plan.selected(source)
    query = cases[followup.CONTROL].query
    atoms, arms = parse_direct(query)
    names = {}
    structure = [tuple(names.setdefault(node, len(names)) for node in triple) for triple in atoms]
    require(not arms and structure == SHAPE and all(
        node.startswith(b"?") == (index in {0, 2, 3, 4}) for node, index in names.items()),
        "wrong control shape")
    payload = acquire.plan.payload(cases, [followup.CONTROL] * len(ORDER))
    require(digest(payload) == INPUT_SHA, "changed control text")
    return payload


def settings(primary):
    record = followup.read(primary, primary)
    require(record[followup.CONTROL]["status"] == "timeout", "second control not censored")
    return dict(format="wd-first-edge-v1", primary=followup.PARENT, control=followup.CONTROL,
                diagnostic_sha256=digest((primary / "diagnostic.json").read_bytes()),
                order=ORDER, limits=LIMITS, outer_seconds=OUTER,
                sources={k: digest(v) for k, v in transformed().items()})


def validate(raw):
    assignments = dict(joined=list(ORDER), limits=LIMITS)
    rows = acquire.validate(raw, assignments, "join")
    require(all(r["status"] in {"count", "timeout", "work", "overflow"} for r in rows.values()),
            "unexpected control refusal")
    return rows


def capture(source, tool, store, index, directory):
    parameters = settings(java.EVIDENCE)
    directory.mkdir()
    journal = directory / "private.jsonl"
    start = time.monotonic()

    def note(stage):
        with journal.open("ab") as f:
            f.write(canonical(dict(stage=stage, elapsed=round(time.monotonic() - start, 3))))

    note("prepare")
    command, _, _ = acquire.setup(source, tool, directory, acquire.registration())
    payload = questions(source)
    copies = []
    for name, data in transformed().items():
        copy = directory / name
        copy.write_bytes(data)
        copies.append(copy)
    require(command[-1] == "HdtSizes" and command[-3] == "-cp", "unexpected JVM")
    java.execute(directory, "compile_order",
                 ["javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC", "--release", "17",
                  "-cp", command[-2], "-d", directory / "classes", *copies])
    note("files")
    base, tail = java.graph_args(store, index)
    note("evaluate")
    raw = java.execute(directory, "order", [*command, *base, "joins", *tail], payload, OUTER)
    validate(raw)
    note("closed")
    with (directory / "order.json").open("xb") as out:
        out.write(canonical(dict(parameters, input_sha256=digest(payload), stream_sha256=digest(raw))))


def read(primary, folder, source=None):
    parameters = settings(primary)
    raw = (folder / "order.out").read_bytes()
    receipt = parse((folder / "order.json").read_bytes())
    require(same(receipt, dict(parameters, input_sha256=INPUT_SHA, stream_sha256=digest(raw))),
            "different order measurement")
    if source is not None:
        require(digest(questions(source)) == receipt["input_sha256"], "different source")
    return validate(raw)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("source", "tool", "store", "index", "directory"):
        parser.add_argument(field, type=Path)
    capture(**vars(parser.parse_args()))
