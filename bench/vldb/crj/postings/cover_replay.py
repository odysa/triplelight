"""Check all seven row layouts against each exact cover/matching control."""
import argparse
import json
from pathlib import Path

from ...wdbench.prepare import digest
from . import linked_dispatch as audit
from .linked_planted import CAP, CASES, collect, fixture, signatures

REVISION = "32372b8107fb753e8219e932005d55ac26904b66"
SCHEDULES = ("cover", "cover-reverse", "matched")
LAYOUTS = ("", "plain-", "suffix-", "slot-", "slotbits-", "linked-", "minority-")
COUNTERS = ("rows", "pairs", "events", "edges", "rounds", "seeks")
FILE = audit.DIRECTORY / "cover.json"


def design():
    for schedule in SCHEDULES:
        for layout in LAYOUTS:
            yield layout+schedule, CAP, list(CASES)


def capture(args):
    def project(batch, _):
        return dict(order=batch["demand_sha256"], counters={key: batch[key] for key in COUNTERS})

    data = collect(args, design(), project, frame_order=True)
    with (args.private / "receipt.json").open("x") as out:
        print(json.dumps(data, sort_keys=True, separators=(",", ":")), file=out)
    return data


def verify(data):
    graph, pool, answers = fixture()
    if (set(data) != {"revision", "builder_sha256", "worker_sha256", "graph", "queries", "runs"}
            or data["revision"] != REVISION or not audit.signature(data["builder_sha256"])
            or not audit.signature(data["worker_sha256"]) or data["graph"] != digest(graph)
            or data["queries"] != {key: digest(case.query) for key, case in pool.items()}):
        raise ValueError("worker or graph mismatch")
    expected = signatures(answers)
    plans = ((schedule, layout+schedule, key) for schedule in SCHEDULES
             for layout in LAYOUTS for key in CASES)
    controls, ordered = {}, {}
    for row, (schedule, policy, key) in zip(data["runs"], plans, strict=True):
        if (set(row) != {"id", "policy", "start", "typed", "ordered_raw", "order", "counters"}
                or row["id"] != key or row["policy"] != policy or type(row["start"]) is not int
                or row["start"] != 1 or row["typed"] != expected[key] or type(row["typed"][0]) is not int
                or not audit.signature(row["ordered_raw"]) or not audit.signature(row["order"])
                or ordered.setdefault(key, row["ordered_raw"]) != row["ordered_raw"]):
            raise ValueError("failed planted typed or ordered answer")
        counts, _ = CASES[key]
        work = row["counters"]
        if (set(work) != set(COUNTERS) or any(type(v) is not int or v < 0 for v in work.values())
                or work["rows"] != sum(counts) or work["pairs"] != len(counts)
                or controls.setdefault((schedule, key), (work, row["order"])) != (work, row["order"])):
            raise ValueError("replay changed the work or demand and event stream")
    return dict(attempts=len(data["runs"]), controls=len(controls), cases=len(ordered))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    new = sub.add_parser("capture")
    new.add_argument("builder", type=Path)
    new.add_argument("binary", type=Path)
    new.add_argument("private", type=Path)
    new.add_argument("--revision", choices=[REVISION], required=True)
    sub.add_parser("report")
    args = parser.parse_args()
    receipt = capture(args) if args.command == "capture" else json.loads(FILE.read_bytes())
    print(json.dumps(verify(receipt), sort_keys=True))
