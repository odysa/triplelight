#!/usr/bin/env python3
"""Verify this finite evidence set offline and optionally unpack the historical outputs."""
import argparse
from collections import Counter
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import observations
import receipts
import suite
import tests
from packet import DATA, DRIVERS, ROOT, UNSUPPORTED, require

PATCH = "af8dc3f833f31ec1c85ea3f32a1279ca4b5d0be09810895a8e8ce255e01a501c"


def check_packet():
    paths = set()
    for entry in (ROOT / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        digest, name = entry.split("  ", 1)
        path = ROOT / name
        require(name not in paths and path.resolve().is_relative_to(ROOT), name)
        require(not path.is_symlink() and suite.file_sha(path) == digest, name)
        paths.add(name)
    actual = {p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*")
              if p.is_file() and p != ROOT / "SHA256SUMS"
              and p.name != ".DS_Store" and "__pycache__" not in p.parts}
    require(paths == actual, f"unregistered or missing packet files {paths ^ actual}")
    require((DATA / "graph-error.txt").read_text(encoding="ascii") == UNSUPPORTED + "\n",
            "unexpected GRAPH diagnostic")


def check(out):
    tests.ROOT = out
    tests.PATH = out / "fixture"
    cases, summary = suite.fixture(tests.PATH, True)
    require(summary["sums_sha256"] == tests.SEAL, "fixture commitment")
    loaded = unittest.defaultTestLoader.loadTestsFromTestCase(tests.Qualification)
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log).run(loaded)
    require(result.testsRun >= 6 and result.wasSuccessful(), log.getvalue())

    answers, plans = receipts.restore(out, cases, summary)
    observations.verify(out, cases, answers, plans)
    for name in ("cli", "dataset"):
        receipts.write(out / "drivers" / (name + ".py"), (DRIVERS / (name + ".py")).read_bytes() + b"\n")
    for group, source in zip(("initial", "variants"), receipts.java_sources(), strict=True):
        receipts.write(out / "drivers" / group / "UnionJena.java", source)
    print(f"Verified {len(cases)} cases, {len(answers)} SELECT receipts and {len(plans)} EXPLAIN receipts.")
    for title, panels in (("CLI", {"cli"}), ("Separate N-Quads", {"default", "populated"}),
                          ("Initial ARQ", {"initial"}), ("ARQ treatments", {"variants"})):
        counts = Counter(row["status"] for (panel, _, _), row in answers.items() if panel in panels)
        print(f"{title} exact {counts['exact']}/{counts.total()}")
    failed = sum(row["status"] == "unsupported_graph" for row in answers.values())
    failed_plans = sum(row["status"] == "unsupported_graph" for row, _ in plans.values())
    print(f"Disk GRAPH unsupported in {failed} SELECTs and {failed_plans} EXPLAINs.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", type=Path, metavar="NEW_DIR",
                        help="retain reconstructed answers, plans, drivers and generated fixture")
    parser.add_argument("--patch", type=Path, help="also authenticate the separate prototype patch")
    args = parser.parse_args()
    check_packet()
    if args.patch is not None:
        require(suite.file_sha(args.patch) == PATCH, "prototype patch differs")
    if args.extract is not None:
        out = args.extract.resolve()
        require(not out.is_relative_to(ROOT), "choose a new location outside the packet")
        out.mkdir()
        check(out)
    else:
        with TemporaryDirectory(prefix="iri-semantics-") as temp:
            check(Path(temp))


if __name__ == "__main__":
    main()
