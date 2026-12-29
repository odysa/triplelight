"""Audit the three independent single-build crossover windows without launching an engine."""

import argparse
import lzma
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks
import display
import findings
import pack
import project
import review
from pack import HERE, checked, emit, require, unpack, wire


def replay(args, tmp):
    b = pack.load(args.results.resolve(), tmp / "kit")
    if args.history:
        pack.history(b, args.history)
    if args.restore:
        pack.emit(args.restore, {"kit/" + k: v for k, v in b.driver.items()} |
                  b.patches | {"repeated-442.md": checked(HERE / "repeated-442.md", pack.PLAN)})
    cases = unpack(checked(HERE / "cases.xz", b.pins["cases"]), 4 << 20)
    plans = review.plans(b, cases)
    raw = review.bodies(b)
    tables = findings.Tables()
    require(list(b.pins["windows"]) == ["01", "02", "03"], "window set")
    for label, pins in b.pins["windows"].items():
        window = unpack(checked(HERE / (label + ".xz"), pins["archive"]), 12 << 20)
        if args.original:
            saved, observations = project.custody(b, args.original.resolve(), label, raw)
            require(wire(saved) == wire(cases) and wire(observations) == wire(window), "projection")
        credits = review.recover(b, cases, plans, raw, label, window)
        tables.add(label, window, credits)
        if label == "01":
            checks.controls(b, cases, plans, raw, window)
        if args.emit:
            emit(args.emit / label, {"report.json": wire(window["report"]),
                                     "observations.json": wire({k: v for k, v in window.items() if k != "report"})})
        del window
    derived = tables.files() | display.artifacts(tables)
    for name, expected in derived.items():
        path = HERE / name
        if name in ("effects.tsv", "cases.tsv"):
            reader = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=16 << 20)
            got = reader.decompress((HERE / (name + ".xz")).read_bytes(), len(expected) + 1)
            require(reader.eof and not reader.unused_data, "table archive framing")
        else:
            got = path.read_bytes()
        require(got == expected, "derived " + name)
    if args.emit:
        emit(args.emit / "tables", derived)


def inventory():
    files = """01.xz 02.xz 03.xz README.md RESULTS.md arq.json cases.tsv.xz cases.xz checks.py
             display.py driver.xz effects.tsv.xz failures.tsv findings.py identity.json interaction.svg
             markers.tsv pack.py project.py repeated-442.md resources.tsv review.py stability.tsv
             verify.py verify.sh""".split()
    for name in files:
        require((HERE / name).is_file() and not (HERE / name).is_symlink(), "packet file type")
    actual = pack.manifest({k: (HERE / k).read_bytes() for k in files})
    require(actual == (HERE / "SHA256SUMS").read_bytes(), "packet inventory")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--results", type=Path, default=HERE.parent, help="parent of sibling packets")
    cli.add_argument("--history", type=Path, help="also compare selected files at the local base commit")
    cli.add_argument("--original", type=Path, help="custodial cross-check of the retained acquisitions")
    cli.add_argument("--emit", type=Path, help="write reports, observations and tables to a new directory")
    cli.add_argument("--restore", type=Path, help="write acquisition driver and patches to a new directory")
    args = cli.parse_args()
    if args.emit:
        require(not args.emit.exists(), "fresh output directory")
    inventory()
    with TemporaryDirectory() as tmp:
        replay(args, Path(tmp))
    print("Verified three windows, 22,716 assignments, 30 refusals, ARQ coverage and time changes")


if __name__ == "__main__":
    main()
