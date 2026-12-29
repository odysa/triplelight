"""Reconstruct both PB459 intakes and check the focused test inventory and phase model."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model
import receipts
import source
from source import HERE, require, sha


def integrity():
    paths = sorted(HERE.iterdir())
    require(all(p.is_file() and not p.is_symlink() for p in paths), "unexpected packet member")
    manifest = "".join(f"{sha(p.read_bytes())}  {p.name}\n" for p in paths if p.name != "SHA256SUMS")
    require((HERE / "SHA256SUMS").read_bytes() == manifest.encode(), "packet seal")


def rejects(action):
    try:
        action()
    except ValueError:
        return
    raise ValueError("mutation escaped")


def controls(files):
    first, final, tests = (files[name] for name in ("intake01.diff", "intake02.diff", "allphases.diff"))
    for old, new in ((b"+        let orders", b"+        let orderz"),
                     (b"-        for (preload", b"-        for (preloaf"),
                     (b"@@ -493,12 +493", b"@@ -493,12 +494")):
        broken = tests.replace(old, new, 1)
        require(broken != tests, "test mutation")
        rejects(lambda: source.relation(first, final, broken))
    rejects(lambda: source.relation(first, final, tests + tests))
    rejects(lambda: receipts.roster({"reader": ["x"] * 14}))
    rejects(lambda: receipts.roster({s: list(range(n)) for s, (n, _) in receipts.COUNTS.items()}))
    # A perpetual retry would incorrectly defer a still-cold third visit.
    cold = (("candidate", 1, 129), ("ready", 2, 130))
    require(model.request(cold, "seen", True) == ("defer", "deferred")
            and model.request(cold, "deferred", True)[0] == "build", "deferral limit")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--gate", type=Path, default=HERE.parent / "bi-pair-adaptive-01")
    ap.add_argument("--fold", type=Path, default=HERE.parent / "bi-pair-fold-01")
    ap.add_argument("--tests", action="store_true", help="run additional drift controls")
    ap.add_argument("--original", type=Path, help="optional parent of the two private focused logs")
    ap.add_argument("--base-source", type=Path, help="optional unmodified #795 source directory")
    ap.add_argument("--adaptive-source", type=Path, help="optional adaptive predecessor source directory")
    ap.add_argument("--extract", type=Path, help="write the four exact patches to a new directory")
    args = ap.parse_args()
    integrity()
    files, pins = source.unpack(args.gate, args.fold)
    for folder, base in ((args.base_source, True), (args.adaptive_source, False)):
        if folder:
            source.check_checkout(folder, files, pins, base=base)
    receipts.verify(args.original)
    require(model.phases() == (HERE / "phases.tsv").read_bytes(), "phase table")
    model.capacity()
    model.predecessor(args.gate)
    if args.tests:
        controls(files)
    if args.extract:
        args.extract.mkdir()
        for name, data in files.items():
            with (args.extract / name).open("xb") as handle:
                handle.write(data)
    print("PB459 source and focused receipts verified. 30 distinct tests per intake.")
    print("64 offsets per policy. Three transient builds at 60–62. No timing or Q4 claim.")


if __name__ == "__main__":
    main()
