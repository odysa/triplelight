"""Replay the 30,336-call lineage experiment from de-identified observations."""

import argparse
import gzip
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analysis
import readings
import tables
from readings import ROOT, check


def seal():
    manifest = (ROOT / "SHA256SUMS").read_text(encoding="ascii")
    expected = {"README.md", "analysis.json.gz", "panels.tsv", "sessions.tsv", "launcher.tsv",
                "calls.tsv.gz", "diagnostics.tsv", "readings.py", "analysis.py", "tables.py",
                "replay.py", "mutations.py"}
    expected.update(tables.path(Path("tables"), name).as_posix() for name in tables.HEADERS)
    for line in manifest.splitlines():
        digest, name = line.split("  ", 1)
        check(name in expected, "unexpected seal entry")
        expected.remove(name)
        check(sha256((ROOT / name).read_bytes()).hexdigest() == digest, f"digest {name}")
    check(not expected, f"unsealed {sorted(expected)}")


def same(a, b, name="analysis"):
    check(type(a) is type(b), name)
    if isinstance(a, dict):
        check(a.keys() == b.keys(), name)
        for key in a:
            same(a[key], b[key], f"{name}/{key}")
    elif isinstance(a, list):
        check(len(a) == len(b), name)
        for i, (x, y) in enumerate(zip(a, b)):
            same(x, y, f"{name}/{i}")
    elif isinstance(a, float):
        check(isclose(a, b, rel_tol=1e-12, abs_tol=1e-14), name)
    else:
        check(a == b, name)


def compare_tables(folder):
    for name in tables.HEADERS:
        opener = gzip.open if name in tables.COMPRESSED else open
        with opener(tables.path(folder, name), "rb") as a, \
                opener(tables.path(ROOT / "tables", name), "rb") as b:
            for actual, recorded in zip(a, b, strict=True):
                check(actual == recorded, f"export differs in {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workload", type=Path, help="also check the public input inventory")
    parser.add_argument("--output", type=Path, help="regenerate all tables in a fresh directory")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--self-test", action="store_true", help="exercise rejection paths")
    choice.add_argument("--rerun", type=Path, help="analyze a distinct complete run")
    args = parser.parse_args()
    seal()
    cases, diagnostics, sessions, clocks, _ = readings.load(args.rerun)
    if args.workload:
        readings.workload(args.workload, cases)
        print("Input inventory and ARQ support counts match.")
    study = analysis.evaluate(cases, sessions, clocks)
    if args.rerun:
        print("New readings, supplied statuses trusted. No comparison to the historical grade.")
    else:
        with gzip.open(ROOT / "analysis.json.gz", "rt", encoding="ascii") as f:
            same(study, json.load(f))
        print("The complete analysis matches the recorded grade.")
    if args.self_test:
        from mutations import test
        test(cases, diagnostics, sessions, study, same)
        print("Mutation and boundary checks passed.")
    print(f"{len(clocks):,} successful calls, {len(sessions)} sessions, "
          f"{len(study['contrasts'])} ordered comparisons.")
    print("Review gates passed:", ", ".join(k for k, ok in study["primary"].items() if ok) or "none")
    if args.output:
        losses, ties = tables.export(args.output, cases, diagnostics, clocks, study)
        if not args.rerun:
            compare_tables(args.output)
            print("Every regenerated table matches after decompression.")
        print(f"{losses:,} strict losses and {ties} ties across unordered call pairs.")


if __name__ == "__main__":
    main()
