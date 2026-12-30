"""Recheck paired access costs and the advice builder without opening an image."""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import account
import holder
import release
import tables
import tests
from account import need


def verify(args):
    files = release.archive()
    receipt, history = release.receipts(release.DATA)
    reg = json.loads(history["registration.json"])
    bill = json.loads(history["build.json"])
    frames, points, plan, control = release.base(args, files, reg)
    need(bill["digest"] == receipt["hashes"]["grid.bin"], "side file pin")
    account.check_builder(plan, reg, bill)
    paired = history["paired.tsv"]
    detail = release.load(release.DATA / "charge.tsv", release.DETAIL)
    records, regions = account.panel(frames, points, paired, detail)
    groups = tables.check_panel(reg, receipt, records)
    need(regions == history["regions.tsv"], "region accounting")
    need(tables.recompute(groups) == history["summary.tsv"], "historical strata")
    need(
        tables.contrasts(groups) == release.load(release.DATA / "contrasts.tsv"),
        "paired contrasts",
    )
    n = tests.run(frames, points, plan, reg, receipt, bill, records, paired, detail)
    print(
        f"1,154 requests, 4,616 paired costs, 22,395,734 grid bytes. Rejected {n} mutations."
    )
    if args.holder:
        need(
            release.receipts(args.holder) == (receipt, history),
            "different measured tables",
        )
        trial = release.load(
            args.holder / "ledger.jsonl", receipt["hashes"]["ledger.jsonl"]
        )
        need(
            holder.project(control, trial, frames) == (paired, detail),
            "holder projection",
        )
        print(
            "Both original ledgers, answers and per-file charges agree. No image or grid opened."
        )
    if args.stage:
        release.stage(args, files)
        print("Restored acquisition source", release.KIT)


def main():
    os.umask(0o077)
    if not __debug__:
        raise RuntimeError("assertions required")
    root = release.HERE.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--probes", type=Path, default=root / "incidence-coarse-probes-01"
    )
    parser.add_argument(
        "--source", type=Path, default=root / "incidence-coarse-source-01"
    )
    parser.add_argument("--results", type=Path, default=root / "incidence-coarse-01")
    parser.add_argument(
        "--stage", type=Path, help="new private location for the historical replay"
    )
    parser.add_argument(
        "--control", type=Path, help="original or fresh paired probe result"
    )
    parser.add_argument("--control-seal", help="external probe receipt digest if fresh")
    parser.add_argument(
        "--holder", type=Path, help="advice trial directory to audit without the grid"
    )
    args = parser.parse_args()
    if (
        args.holder is not None or args.control_seal is not None
    ) and args.control is None:
        parser.error("--control is required with --holder and --control-seal")
    verify(args)


if __name__ == "__main__":
    main()
