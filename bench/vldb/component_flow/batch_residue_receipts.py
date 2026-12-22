"""Generate, check or fully replay the endpoint-residue audit."""

import argparse
from collections import Counter
from fractions import Fraction
import gzip
import hashlib
import json
from pathlib import Path

from .batch_receipts import ROOT, check as replay_rows, compare, encode, maximum, total
from .batch_residue_cases import exceptions, pulse_panel
from .batch_residue_checks import check, curves, profiles
from .validate import prove

TRACE = "batch-residue.jsonl.gz"
SUMMARY = "batch-residue-summary.json"


def generate():
    for n in range(1, 8):
        for h in range(1, n + 1):
            for ends, data in profiles(n, h):
                yield encode(("profile", (n, h, ends), check(data)))
    for h in range(1, 129):
        for key, row in curves(h):
            yield encode(("price", key, row))
    for source in (pulse_panel, exceptions):
        for row in source():
            yield encode(row)


def score(arm, key, row, results):
    tally = results.setdefault(arm, dict(direct=0, primary_changes=0))
    optimum = total(row["best"])
    duration = len(row["residue"])
    bills = [row["best"], row["greedy"], row["scalar"], *row["residue"], *row["clipped"]]
    prove(len(row["clipped"]) == duration, "phase count")
    prove(all(r[-1] == (arm == "success") and total(r) >= optimum for r in bills), "bad scan")
    tally["direct"] += len(bills)
    tally["primary_changes"] += sum(bill[0] != row["best"][0] for bill in row["residue"])
    value = Fraction(sum(map(total, row["residue"])), duration)
    control = Fraction(sum(map(total, row["clipped"])), duration)
    maximum(tally, "worst", value, optimum, key)
    for other, baseline in (
        ("greedy", total(row["greedy"])),
        ("scalar", total(row["scalar"])),
        ("clipped", control),
        ("offline", optimum),
    ):
        compare(tally, "vs_" + other, value, baseline)


def summarize(lines):
    digest = hashlib.sha256()
    counts, geometry = Counter(), Counter()
    profiles_failed = 0
    first = None
    scans = {}
    winners = []
    for line in lines:
        digest.update(line)
        arm, key, row = json.loads(line)
        counts[arm] += 1
        if arm == "profile":
            for name, count in zip(
                ("intervals", "forced", "supports", "equal", "clipped_excess"), row[:-1], strict=True
            ):
                geometry[name] += count
            prove(bool(row[-1]) == bool(row[-2]), "wrong clipped counterexample")
            if row[-1]:
                profiles_failed += 1
                first = first or [key, row[-1]]
        elif arm == "price":
            if key[1] == 1:
                winners.append((key[0], *row))
        elif arm in ("jump", "short", "shift", "success"):
            score(arm, key, row, scans)
        else:
            raise ValueError("unknown receipt")
    prove(counts == dict(profile=16699, price=768, jump=4544, short=7, shift=64, success=8), "missing cases")
    prove(not any(scans[k]["primary_changes"] for k in ("jump", "short")), "lost invariant")
    prove(scans["shift"]["primary_changes"] > 0 and first, "missing counterexamples")
    return dict(
        format="batch-residue-v1",
        ordered_sha256=digest.hexdigest(),
        records=counts,
        geometry=geometry,
        clipped_profiles_exceeding=profiles_failed,
        clipped_first=first,
        scans=scans,
        unit_prices=winners,
    )


def run(mode, folder):
    if mode == "write":
        folder.mkdir(mode=0o700)
        with (
            (folder / TRACE).open("xb") as raw,
            gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as out,
        ):
            out.writelines(generate())
    with gzip.open(folder / TRACE, "rb") as raw:
        report = summarize(replay_rows(raw, generate()) if mode == "replay" else raw)
    formatted = encode(report, False)
    if mode == "write":
        (folder / SUMMARY).write_bytes(formatted)
    else:
        prove((folder / SUMMARY).read_bytes() == formatted, "changed summary")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("write", "verify", "replay"))
    parser.add_argument("directory", nargs="?", type=Path)
    args = parser.parse_args()
    if args.mode == "write" and args.directory is None:
        parser.error("supply a fresh directory")
    report = run(args.mode, args.directory or ROOT)
    print(report["ordered_sha256"], report["records"])
