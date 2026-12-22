"""Run the frozen two-pass calculation in a private directory, preserving every refusal."""
import argparse
from pathlib import Path
import time

from . import acquire, java, pair_plan, pair_wire
from .capture import canonical
from audit_pack import parse, require, same
from prepare import digest

PLAN = "a2be1bfaadebe7ea42e6d3d5fb7b30bfb1b6527bc20f76e801d76c8c43c37f66"
TINY = "b20a2b6349029c363ade8b747f4659c4687cdac18dcfeb0465962285e0950583"


def registration():
    plan = (pair_plan.EVIDENCE / "registration.json").read_bytes()
    tiny = (pair_plan.EVIDENCE / "fixtures.json").read_bytes()
    require(digest(plan) == PLAN and digest(tiny) == TINY, "different registration or controls")
    record = parse(plan)
    prior = acquire.registration()
    require(record["direct_registration"] == acquire.PIN and same(record["graph"], prior["graph"])
            and record["jdk"] == prior["jdk"] and same(record["limits"], pair_plan.LIMITS)
            and same(record["sources"], pair_plan.sources()) and same(record["domain"], pair_plan.domain())
            and record["primary"] + record["later"] == list(pair_plan.CASES), "changed capture environment")
    return record


def run(source, tool, store, index, directory):
    directory.mkdir()
    record = registration()
    started = time.monotonic()

    def log(stage, **fields):
        entry = dict(stage=stage, elapsed=round(time.monotonic() - started, 3), **fields)
        with (directory / "private.jsonl").open("ab") as f:
            f.write(canonical(entry))

    log("prepare")
    command, payload, active = pair_plan.setup(source, tool, directory)
    require(same(active, record), "different syntax, JVM or plan")
    log("files")
    head, tail = java.graph_args(store, index)
    log("count")
    raw = java.execute(directory, "frequency", [*command, *head, "mapped", *tail],
                       payload, record["limits"]["seconds"])
    answers = pair_wire.decode(raw)
    log("complete", status=answers["primary"]["status"], stream_sha256=digest(raw))
    with (directory / "capture.json").open("xb") as f:
        f.write(canonical(dict(plan=PLAN, fixture=TINY, stream_sha256=digest(raw))))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "tool", "store", "index", "directory"):
        cli.add_argument(key, type=Path)
    run(**vars(cli.parse_args()))
