"""Replay exact fixed-plan tests on synthetic binary matrices, using only Python."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import os
import sys


ROOT = Path(__file__).resolve().parent
HISTORY = "489a8931d42adaee22d3b00502078e517948a4aba006cc7a0fa52c83da6a1e87"
PRICED = "898343997a2ccd2814e7566153f47b73b1737664c819ef106e60f4c915bd1afb"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sources(base, pin, folders=()):
    """Check this inventory or the two historical source directories we use."""
    inventory = base / "SHA256SUMS"
    require(inventory.is_file() and not inventory.is_symlink(), inventory)
    manifest = inventory.read_bytes()
    if pin is not None:
        require(sha256(manifest).hexdigest() == pin, "wrong source inventory")
    lines = manifest.decode("ascii").splitlines()
    if folders:
        lines = [s for s in lines if s[66:].startswith(tuple(f + "/" for f in folders))]
    actual = []
    for prefix in folders or (".",):
        directory = base / prefix
        require(directory.is_dir() and not directory.is_symlink(), directory)
        for path in directory.rglob("*"):
            require(not path.is_symlink(), path)
            if path.is_dir() or path == inventory:
                continue
            require(path.is_file(), path)
            actual.append(f"{sha256(path.read_bytes()).hexdigest()}  {path.relative_to(base).as_posix()}")
    require(actual and sorted(actual) == sorted(lines), f"changed sources under {base}")


def static(history, full):
    os.environ.pop("MARGIN_REVISION", None)
    run_path(str(history / "margin1261/tests.py"))["run"](not full)
    audit = history / "marginaudit1262"
    examples = run_path(str(audit / "examples.py"))
    examples["small_low"]()
    for t in (*range(3, 10), 10**35):
        examples["low_family"](t)
    result = run_path(str(audit / "verify.py"))["run"]("full" if full else "tiny")
    if not full:
        require(result["signature"] == "aab1315ce849d947fad54e7af1e1f379d6dc274d66b811e2547f680072bf4fec",
                "unexpected tiny projection signature")
    print("scalar projections", result)


def execute_cases(full):
    checks = run_path(str(ROOT / "multiplan1282/tests.py"))
    if full:
        checks["test"]()
        return
    counts = Counter()
    for shape in [(0, 0), (0, 2), (3, 0), (1, 3), (2, 2), (2, 3)]:
        checks["simple"](*shape, counts)
    checks["corners"](counts)
    require(counts["relations"] == 95 and counts["outputs"] == 475, counts)
    require(counts["high"] and counts["low"], counts)
    print("batch execution", dict(counts))


def batch(full):
    execute_cases(full)
    audit = ROOT / "multiaudit1277"
    solver = ROOT / "multiplan1282/priced.py"
    controls = run_path(str(audit / "controls.py"))
    controls["local"]()
    controls["scope"]()
    from crosscheck import main as compare
    from symbolic import check
    from certificates import main as inspect
    for suite in (["core", "synthetic", "binary"] if full else ["core"]):
        args = [str(solver), PRICED, suite]
        compare(args)
        inspect(args)
    shapes = [(3, 3)]
    if full:
        from hubs import test
        test()
        shapes += [(2, n) for n in range(2, 7)] + [(3, 4), (3, 5), (4, 4)]
    totals = Counter()
    for m, n in shapes:
        stats = check(m, n)
        print("symbolic", m, n, dict(sorted(stats.items())))
        del stats["max_rounds"]
        totals.update(stats)
    require(totals["plans"] == (13744 if full else 256), totals)
    print("symbolic totals", dict(sorted(totals.items())))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("suite", nargs="?", default="tiny",
                        choices=("tiny", "static", "batch", "static-full", "batch-full"))
    parser.add_argument("--margin", type=Path, default=ROOT.parent / "incidence-margin-source-01")
    parser.add_argument("--pin", help="trusted SHA-256 of this packet's SHA256SUMS")
    args = parser.parse_args()
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, "use -IBS")
    sources(ROOT, args.pin)
    if args.suite == "tiny" or args.suite.startswith("static"):
        sources(args.margin, HISTORY, ("margin1261", "marginaudit1262"))
        static(args.margin, args.suite == "static-full")
    if args.suite == "tiny" or args.suite.startswith("batch"):
        batch(args.suite == "batch-full")
