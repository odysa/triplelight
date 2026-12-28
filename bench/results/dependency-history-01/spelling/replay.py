"""Replay the 121,344-call spelling experiment from de-identified observations."""

import argparse
import gzip
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import criteria
import observations
import tables
from observations import ROOT, check


def seal():
    manifest = (ROOT / "SHA256SUMS").read_text(encoding="ascii")
    expected = {"README.md", "analysis.json.gz", "panels.tsv", "sessions.tsv", "launcher.tsv",
                "calls.tsv.gz", "diagnostics.tsv", "observations.py", "criteria.py", "tables.py",
                "replay.py", "mutations.py", "checks.tsv.gz", "binding.json"}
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
    parser.add_argument("--siblings", type=Path, help="also bind the generator, first and methods packets")
    parser.add_argument("--output", type=Path, help="regenerate tables in a new directory")
    parser.add_argument("--expand-losses", type=Path, help="write every slower policy pair to a fresh gzip")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--self-test", action="store_true", help="exercise rejection and estimator tests")
    choice.add_argument("--rerun", type=Path, help="score a distinct complete spelling acquisition export")
    args = parser.parse_args()
    seal()
    cases, counters, sessions, clocks, portable = observations.load(args.rerun)
    if args.siblings:
        observations.siblings(args.siblings, cases, counters)
        print("Sibling reference digests, assignment and diagnostic counters match.")
    study = criteria.evaluate(cases, sessions, clocks)
    if args.rerun:
        profile = "portable" if portable else "Darwin"
        print(f"New {profile} export. Validation of responses relies on the acquisition checks.")
    else:
        with gzip.open(ROOT / "analysis.json.gz", "rt", encoding="ascii") as f:
            same(study, json.load(f))
        print("Complete analysis matches the archived grade.")
    if args.self_test:
        from mutations import test
        test(cases, sessions, study, same)
        print("Mutation, threshold and held-block tests passed.")
    accepted = sum(v["passed"] for k, v in study["group"].items() if k.startswith("review/ti/"))
    print(f"{study['n']:,} observations, {len(sessions)} sessions, {len(counters):,} diagnostics.")
    print(f"Primary cells passed {accepted}/4. Joint gate {'pass' if study['gate'] else 'fail'}.")
    if args.output:
        tables.export(args.output, counters, clocks, study)
        if not args.rerun:
            compare_tables(args.output)
            print("Every regenerated table matches after decompression.")
    if args.expand_losses:
        losses, ties = tables.expand(args.expand_losses, clocks)
        print(f"Expanded {losses:,} strict losses. {ties:,} ties.")


if __name__ == "__main__":
    main()
