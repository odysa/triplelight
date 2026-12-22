"""Open one independently registered formula only after two prior nonresponses."""
import argparse
from pathlib import Path

from . import guarded, java, pair_trial, separator, separator_trial
from .capture import canonical
from audit_pack import parse, require, same
from prepare import digest

PLAN = "de14d968ea1d24419818f68b7f53bfcdfd9f050fabf4ac256db4ecc81efa69f2"
FIXTURES = "a545a319e9a99b3cc040d5eebba77a3499dd838254c898d63983c9815752bc38"


def registration():
    root = guarded.EVIDENCE
    raw = (root / "registration.json").read_bytes()
    require(digest(raw) == PLAN and digest((root / "fixtures.json").read_bytes()) == FIXTURES,
            "different registration or controls")
    record = parse(raw)
    prior = pair_trial.registration()
    require(guarded.LABEL in separator_trial.registration()["focus"] and record["source"] == guarded.LABEL
            and record["pattern"] == guarded.SHAPE and same(record["limits"], guarded.LIMITS)
            and record["implementation"] == digest(guarded.HERE.read_bytes())
            and record["pair"] == pair_trial.PLAN and record["separator"] == separator_trial.PIN
            and record["triggers"] == sorted(separator.FAILED) and record["jdk"] == prior["jdk"]
            and same(record["domain"], prior["domain"]) and same(record["graph"], prior["graph"]),
            "condition or identity changed")
    return record


def receipt(trigger, stream):
    return dict(plan=PLAN, controls=FIXTURES, source=trigger, stream_sha256=digest(stream))


def capture(source, tool, store, index, separators, directory):
    record = registration()
    decision = guarded.trigger(separators)
    require(decision["needed"], "prior count present, do not run the fallback")
    directory.mkdir()
    with (directory / "condition.json").open("xb") as out:
        out.write(canonical(decision))
    command, payload, plan = guarded.prepare(source, tool, directory)
    require(same(plan, record), "live code or settings changed")
    head, tail = java.graph_args(store, index)
    raw = java.execute(directory, "guarded", [*command, *head, "mapped", *tail],
                       payload, record["limits"]["seconds"])
    guarded.decode(raw)
    with (directory / "capture.json").open("xb") as out:
        out.write(canonical(receipt(decision, raw)))


def counts(directory, separators):
    registration()
    decision = guarded.trigger(separators)
    stream = (directory / "guarded.out").read_bytes()
    saved = parse((directory / "capture.json").read_bytes())
    require(decision["needed"] and same(saved, receipt(decision, stream)), "decision or result drift")
    return {guarded.LABEL: guarded.decode(stream)["rows"]}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "tool", "store", "index", "separators", "directory"):
        cli.add_argument(name, type=Path)
    capture(**vars(cli.parse_args()))
