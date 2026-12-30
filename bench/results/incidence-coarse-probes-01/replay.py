"""Audit the public cost projection, optionally comparing a holder's original data."""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bundle
import projection
import totals
from bundle import EVIDENCE, digest, load, schedule
from projection import need


def verify_projection(public, frames):
    projection.check_status(frames, public["status"])
    tables = totals.summarize(frames, schedule.tier)
    for name, data in tables.items():
        if name in public["hashes"]:
            need(digest(data) == public["hashes"][name], "historical " + name)
        if name != "frames.tsv":
            need(load(EVIDENCE / name) == data, "public " + name)


def holder(folder, seal, public, panel, costs):
    import report

    actual = json.loads(load(folder / "receipt.json", seal, 65536))
    reg = load(folder / "registration.json", actual["registration"], 65536)
    need(
        json.loads(reg) == {k: actual[k] for k in ("kit", "access", "inputs", "tiny")},
        "holder registration",
    )
    # Fresh native acquisition can have a different executable and RSS receipt.
    need(
        report.compact(actual) == load(folder / "receipt.json", seal, 65536)
        and report.compact(json.loads(reg)) == reg,
        "holder receipt format",
    )
    fresh = actual["inputs"]["verified"]
    need(
        len(bytes.fromhex(fresh)) == 32
        and actual
        == public
        | {
            "inputs": public["inputs"] | {"verified": fresh},
            "registration": digest(reg),
        },
        "holder receipt differs",
    )
    raw = load(folder / "ledger.jsonl", public["hashes"]["ledger.jsonl"])
    ledger = [json.loads(line) for line in raw.splitlines()]
    need(raw == b"".join(map(report.compact, ledger)), "holder ledger format")
    status, tables = report.analyze(panel, ledger, False)
    need(status == public["status"], "answer or law failure")
    for name, data in tables.items():
        need(data == load(folder / name, public["hashes"][name]), "holder table")
    need(
        projection.strip(ledger) == costs, "cost projection differs from holder ledger"
    )
    print(
        "Private ledger matches its historical digest, answer checks and every public cost."
    )


def main():
    if not __debug__:
        raise RuntimeError("assertions required")
    os.umask(0o077)
    root = bundle.HERE.parent
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=root / "incidence-coarse-source-01")
    p.add_argument("--results", type=Path, default=root / "incidence-coarse-01")
    p.add_argument(
        "--stage", type=Path, help="fresh path to restore the acquisition tools"
    )
    p.add_argument("--holder", type=Path, help="private probe results with raw ledger")
    p.add_argument(
        "--seal", help="external receipt.json digest for a fresh acquisition"
    )
    args = p.parse_args()
    if args.seal is not None and args.holder is None:
        p.error("--seal requires --holder")
    bundle.verify_package()
    public, panel, files = bundle.historical(
        args.source.resolve(), args.results.resolve()
    )
    costs = load(
        EVIDENCE / "costs.tsv",
        "d143430647920b99551493a6703df1f3299582c1b4461e6d9acd5be872340c10",
    )
    frames = projection.parse(costs, panel, schedule.points)
    verify_projection(public, frames)
    import tests

    tests.reject_mutations(panel, costs, frames, public, verify_projection)
    print(
        "62 frames, 1,154 requests, 248 negative cases. Cost tables and mutation checks passed."
    )
    if args.holder:
        holder(args.holder, args.seal or bundle.RECEIPT, public, panel, costs)
    if args.stage:
        for protected in (args.source, args.results, args.holder):
            if protected is not None:
                need(
                    not args.stage.resolve().is_relative_to(protected.resolve()),
                    "stage outside the input releases",
                )
        bundle.restore(args.stage, files)
        print("Restored historical probe tools", bundle.KIT)


if __name__ == "__main__":
    main()
