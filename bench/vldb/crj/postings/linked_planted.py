"""Adversarial duplicate bags for linked replay, with planted typed answers."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from ...wdbench.budget_report import records, validate
from ...wdbench.prepare import digest
from . import linked_dispatch as audit

CASES = {
    "dominant": ([4096] + [1]*16, {0}),
    "rare": ([4096] + [1]*16, set(range(1, 17))),
    "tie": ([2048, 1024, 1024], {0}),
    "none": ([63, 64, 65], set()),
    "all": ([63, 64, 65], {0, 1, 2}),
    "partial": ([31, 2], {1}),
}
CAP = 128
BUILDER = "f6227fc5fb83a671c0f0dfb43fbf7f0e9d97cc23"


def fixture():
    graph, pool, answers = [], {}, {}
    for key, (counts, positive) in CASES.items():
        prefix = f"urn:{key}:"
        query = (f"SELECT ?x ?y WHERE {{ ?row <{prefix}l> ?x . ?row <{prefix}r> ?y . "
                 f"?x (<{prefix}p>)+ ?y . }}")
        pool[key] = argparse.Namespace(query=query.encode(), variables={"x", "y"})
        answers[key] = []
        for d, count in enumerate(counts):
            x, y = f"{prefix}s{d}", f"{prefix}t{d}"
            # Every source has at least one edge. Negative ones reach a decoy.
            dest = y if d in positive else prefix+"dead"
            graph.append(f"<{x}> <{prefix}p> <{dest}> .")
            for i in range(count):
                row = f"{prefix}row{d}-{i}"
                graph.extend((f"<{row}> <{prefix}l> <{x}> .", f"<{row}> <{prefix}r> <{y}> ."))
                if d in positive:
                    answers[key].append(dict(x=dict(type="uri", value=x), y=dict(type="uri", value=y)))
    return ("\n".join(graph)+"\n").encode(), pool, answers


def design():
    return [(mode, CAP, list(CASES)) for mode in audit.PANEL]


def collect(args, plan, projection, *, frame_order=False):
    """Build the synthetic store once and retain each private attempt before projecting."""
    plan = tuple(plan)
    audit.setup()
    args.private.mkdir(mode=0o700)
    source, store = args.private / "input.nt", args.private / "store"
    graph, pool, _ = fixture()
    source.write_bytes(graph)
    subprocess.run([args.builder, "build-disk", source, store, "--build-external"], check=True)
    inputs = args.private / "inputs"
    cfg = argparse.Namespace(private=inputs, binary=args.binary, store=store,
                             revision=args.revision, stop_before=None)
    audit.capture(cfg, pool, graph.count(b"\n"), plan, frame_order=frame_order)
    data = dict(revision=args.revision, graph=digest(graph),
                worker_sha256=digest(args.binary.read_bytes()), builder_sha256=digest(args.builder.read_bytes()),
                queries={key: digest(case.query) for key, case in pool.items()}, runs=[])
    for mode, cap, keys in plan:
        folder = inputs / f"{mode}-{cap}"
        attempts = audit.lines(folder / "attempts.jsonl")
        budgets = records(folder / "budget.jsonl", len(keys), cap)
        for sample, report in zip(attempts, budgets, strict=True):
            batch, = sample["batches"]
            if (sample["status"] != "ok" or sample["id_rows"] != sample["typed"][0]
                    or batch["strategy"] != mode or batch["eligible"] is not True or batch["fallback"] is not False
                    or batch["peak_bytes"] > report["peak_reserved_bytes"]):
                raise ValueError(f"see retained {mode} attempt {sample['id']}")
            data["runs"].append(dict(id=sample["id"], policy=mode, start=sample["start"], typed=sample["typed"],
                                     ordered_raw=sample["ordered_raw"], **projection(batch, report)))
    return data


def capture(args):
    def project(batch, report):
        stats = {k: batch[k] for k in ("rows", "pairs", "peak_bytes", "replay_bytes", "events", "edges",
                                      "retained_rows", "marked_rows", "complement") if k in batch}
        return dict(stats=stats, memory=report)

    data = collect(args, design(), project)
    data["builder"] = args.builder_revision
    with (args.private / "receipt.json").open("x") as output:
        print(json.dumps(data, sort_keys=True, indent=2), file=output)


def signatures(answers):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "wdbench"))
    from run import canonical

    expected = {}
    for key, bindings in answers.items():
        wire = dict(head=dict(vars=["x", "y"]), results=dict(bindings=bindings))
        expected[key] = canonical(json.dumps(wire).encode(), False)
    return expected


def verify(data):
    graph, pool, answers = fixture()
    if (set(data) != {"builder", "revision", "graph", "worker_sha256", "builder_sha256", "queries", "runs"}
            or data["builder"] != BUILDER or data["revision"] != audit.REVISION
            or not all(audit.signature(data[k]) for k in ("worker_sha256", "builder_sha256"))
            or data["graph"] != digest(graph)
            or data["queries"] != {key: digest(case.query) for key, case in pool.items()}):
        raise ValueError("planted worker or input changed")
    expected = signatures(answers)
    summary, identities = {}, {}
    plan = ((m, cap, i, key) for m, cap, keys in design() for i, key in enumerate(keys, 1))
    for row, (mode, cap, i, key) in zip(data["runs"], plan, strict=True):
        counts, positive = CASES[key]
        stats = row["stats"]
        validate(row["memory"], i, cap)
        numbers = {"rows", "pairs", "peak_bytes", "replay_bytes", "events", "edges", "retained_rows"}
        extra = set() if mode.startswith("slot") else {"marked_rows", "complement"}
        if (set(row) != {"id", "policy", "start", "typed", "ordered_raw", "stats", "memory"}
                or row["id"] != key or row["policy"] != mode or type(row["start"]) is not int or row["start"] != 1
                or row["typed"] != expected[key] or type(row["typed"][0]) is not int
                or not audit.signature(row["ordered_raw"])
                or row["ordered_raw"] != identities.setdefault(key, row["ordered_raw"])
                or set(stats) != numbers | extra or any(type(stats[k]) is not int or stats[k] < 0 for k in numbers)
                or stats["rows"] != sum(counts) or stats["pairs"] != len(counts)
                or stats["peak_bytes"] > row["memory"]["peak_reserved_bytes"] or stats["replay_bytes"]
                or stats["edges"] > stats["events"]):
            raise ValueError("planted result or reservation mismatch")
        audit.check_masks(dict(stats, policy=mode, counters=stats), len(answers[key]), len(positive))
        if mode == "minority4":
            summary[key] = {k: stats[k] for k in ("rows", "pairs", "retained_rows", "marked_rows", "complement")}
    return dict(triples=graph.count(b"\n"), attempts=len(data["runs"]), minority=summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    private = commands.add_parser("capture")
    for key in ("builder", "binary", "private"):
        private.add_argument(key, type=Path)
    private.add_argument("--revision", required=True, choices=[audit.REVISION])
    private.add_argument("--builder-revision", required=True, choices=[BUILDER])
    commands.add_parser("report")
    args = parser.parse_args()
    if args.action == "capture":
        capture(args)
    else:
        print(json.dumps(verify(json.loads((audit.DIRECTORY / "planted.json").read_bytes())),
                         sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
