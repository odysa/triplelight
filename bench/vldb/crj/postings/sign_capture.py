"""Private local or GCP structural diagnostic. No throughput claims from these clocks."""
import argparse
import json
import platform
from pathlib import Path
import subprocess

from ...wdbench.budget_report import records
from ...wdbench.prepare import digest
from . import linked_dispatch as audit
from .sign_cases import CASES, fixture

REVISION = "5b3e2257b31dc3e1374f5e0c4bc8daaa4fc0cacd"
DIRECTORY = audit.DIRECTORY.parent / "sign-prefix"
POLICIES = dict(linked="linked4", minority="minority4", exact="minority-exact4",
                twice="minority-twice4", guard="minority-guard4")
CAP = 128
COUNTERS = ("rows", "pairs", "events", "edges", "seeks", "rounds", "replay_bytes", "retained_rows",
            "marked_rows", "complement", "peak_bytes")
CLOCKS = ("group_ns", "replay_ns", "filter_ns")
PREFIX = ("sign_prefix_labels", "sign_prefix_no", "sign_prefix_yes", "sign_prefix_ns")


def blocks(policies=POLICIES, cases=CASES):
    """One order audit, then every cyclic policy order and its mirror."""
    arms, keys = list(policies), list(cases)
    yield 0, arms, keys
    for i in range(len(arms)):
        order = arms[i:]+arms[:i]
        rotation = keys[2*i:]+keys[:2*i]
        yield 2*i+1, order, rotation
        yield 2*i+2, order[::-1], rotation[::-1]


def source(graph, pool, revision=REVISION):
    return dict(version=1, revision=revision, graph=digest(graph), memory_mib=CAP, rayon=2,
                queries={key: digest(case.query) for key, case in pool.items()})


def capture(args, policies=POLICIES, cases=CASES):
    audit.setup()
    args.private.mkdir(mode=0o700)
    graph, pool = fixture(cases)
    metadata = source(graph, pool, args.revision)
    metadata.update(host=args.host, system=platform.system(), machine=platform.machine(),
                    builder_sha256=digest(args.builder.read_bytes()),
                    worker_sha256=digest(args.binary.read_bytes()))
    boot = Path("/proc/sys/kernel/random/boot_id")
    if args.host == "gcp-diagnostic":
        metadata["boot_sha256"] = digest(boot.read_bytes())
    (args.private / "source.json").write_text(json.dumps(metadata, sort_keys=True))
    path, store = args.private / "graph.nt", args.private / "store"
    path.write_bytes(graph)
    subprocess.run([args.builder, "build-disk", path, store, "--build-external"], check=True)
    for block, arms, keys in blocks(policies, cases):
        cfg = argparse.Namespace(private=args.private / str(block), store=store,
                                 binary=args.binary, revision=args.revision, stop_before=None)
        audit.capture(cfg, pool, graph.count(b"\n"),
                      [(policies[arm], CAP, keys) for arm in arms], frame_order=block == 0)
    if args.host == "gcp-diagnostic" and digest(boot.read_bytes()) != metadata["boot_sha256"]:
        raise ValueError("boot changed during diagnostic")


def project(private, policies=POLICIES, extra=(), optional=(), cases=CASES):
    metadata = json.loads((private / "source.json").read_bytes())
    yield metadata
    for block, arms, keys in blocks(policies, cases):
        root = private / str(block)
        if json.loads((root / "origin.json").read_bytes()) != {k: metadata[k] for k in ("revision", "worker_sha256")}:
            raise ValueError("worker changed between blocks")
        for arm in arms:
            folder = root / f"{policies[arm]}-{CAP}"
            attempts = audit.lines(folder / "attempts.jsonl")
            budgets = records(folder / "budget.jsonl", len(keys), CAP)
            for sample, report in zip(attempts, budgets, strict=True):
                row = dict(block=block, arm=arm, id=sample["id"], status=sample["status"],
                           start=sample["start"], peak_reserved_bytes=report["peak_reserved_bytes"])
                if sample["status"] != "ok":
                    yield row
                    continue
                batch, = sample["batches"]
                if (sample["id_rows"] != sample["typed"][0] or batch["strategy"] != policies[arm]
                        or batch["eligible"] is not True or batch["fallback"] is not False):
                    raise ValueError(f"see retained block {block}, {arm}, {sample['id']}")
                row.update(typed=sample["typed"], ordered_raw=sample["ordered_raw"], ids_ns=sample["ids_ns"])
                row.update((k, batch[k]) for k in (*COUNTERS, *CLOCKS, *extra))
                row.update((k, batch[k]) for k in (*PREFIX, "demand_sha256", *optional) if k in batch)
                yield row


def main(revision=REVISION, policies=POLICIES, extra=(), optional=(), cases=CASES):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("builder", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("private", type=Path)
    parser.add_argument("--revision", choices=[revision], required=True)
    parser.add_argument("--host", choices=["shared-host", "gcp-diagnostic"], required=True)
    args = parser.parse_args()
    capture(args, policies, cases)
    with (args.private / "runs.jsonl").open("x") as stream:
        for row in project(args.private, policies, extra, optional, cases):
            print(json.dumps(row, sort_keys=True, separators=(",", ":")), file=stream)


if __name__ == "__main__":
    main()
