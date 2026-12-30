"""Verify this source inventory, then run synthetic switch checks in memory."""
from argparse import ArgumentParser
from contextlib import chdir, redirect_stdout
from hashlib import sha256
from io import StringIO
from json import loads
from pathlib import Path
from runpy import run_path
import sys


ROOT = Path(__file__).resolve().parent


def checked(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 128 * 1024:
        raise ValueError(f"Expected a small regular file at {path.name}")
    return path.read_bytes()


def inventory(expected):
    manifest = ROOT / "SHA256SUMS"
    data = checked(manifest)
    digest = sha256(data).hexdigest()
    if expected is not None and expected != digest:
        raise ValueError("Incorrect inventory digest")
    entries = [
        f"{sha256(checked(path)).hexdigest()}  {path.name}\n"
        for path in sorted(ROOT.iterdir()) if path != manifest
    ]
    if not entries or "".join(entries).encode("ascii") != data:
        raise ValueError("Inventory differs from the source directory")
    return digest


def capture(script, *args):
    result = StringIO()
    original = sys.argv
    try:
        sys.argv = [script, *args]
        with chdir(ROOT), redirect_stdout(result):
            run_path(script, run_name="__main__")
    finally:
        sys.argv = original
    return result.getvalue()


def original(full):
    # Original construction. Its signed sums and 4N bound are checked in verify.py.
    sizes = [(2, 3, 1), (3, 3, 1), (3, 4, 1)]
    if full:
        sizes += [(3, 5, 1), (4, 4, 1), (4, 4, 2)]
    output = capture("verify.py", *(["--full"] if full else []))
    fields = ("families", "pairs", "distinct_switches", "trades",
              "max_trades", "indirect", "compatible_masks")
    expected = [
        (54, 12, 12, 12, 1, 0, 24),
        (346, 264, 216, 360, 4, 18, 912),
        (2120, 4560, 2664, 7752, 5, 216, 27840),
    ]
    for k, (line, size) in enumerate(zip(output.splitlines(), sizes, strict=True)):
        row = loads(line)
        if (row["rows"], row["cols"], row["split"]) != size:
            raise ValueError("Grid mismatch")
        if row["matrices"] != 1 << (size[0] * size[1]):
            raise ValueError("Incomplete enumeration")
        values = tuple(row.get(key, 0) for key in fields)
        if k < len(expected) and values != expected[k]:
            raise ValueError("Unexpected original totals")
        if not 0 < row["families"] < row["matrices"] or row["pairs"] <= 0:
            raise ValueError("No ambiguous family")
    print(output, end="")


# All short constructions below exercise a separate N-2 check in short.py.
CASES = {
    "walks": ("walks.py", (),
              "directed and bag-union counts [2, 9] [1, 8] loop [1, 4]\n"),
    "tight": ("short.py", (), """k 2 changed 8 minimum 4
k 3 changed 18 minimum 12
k 4 changed 32 minimum 24
k 5 changed 50 minimum 40
"""),
    "short33": ("short.py", ("3", "3", "1"),
                "(3, 3, 1) {'pairs': 264, 'trades': 312}\n"),
    "short34": ("short.py", ("3", "4", "1"),
                "(3, 4, 1) {'pairs': 4560, 'trades': 6148}\n"),
    "short34split": ("short.py", ("3", "4", "2"),
                     "(3, 4, 2) {'pairs': 1504, 'trades': 1776}\n"),
    "group": ("groups.py", ("1",),
              "refinement 1 nontrivial family-mask pairs {False: 448, True: 5824}\n"),
    "groupsplit": ("groups.py", ("2",),
                   "refinement 2 nontrivial family-mask pairs {True: 4744, False: 120}\n"),
    "posterior": ("posterior.py", (),
                  "leaves 20 completions 2 changed 8 terms 4\n"),
    "product": ("separate.py", (),
                "tested 700 supports, 576 nonempty, 260 infeasible fractions\n"),
    "general": ("separate_check.py", (),
                "96 patterns, nonempty conflict families (mod 6, dot, products) [69, 68, 68]\n"),
    "hard": ("check.py", (), """Single 4 by 4 cell (fillings, masks, valid) (90, 256, 166)
Three cells (fillings, masks, valid) (16, 256, 196)
Cross-column only (16, 256, 220)
Cross-row only (16, 256, 220)
67 terminal-cut instances matched in both price models
"""),
}


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--pin", help="Independent SHA-256 digest of SHA256SUMS")
    cli.add_argument("--suite", choices=("all", "inventory", "original", *CASES), default="all")
    cli.add_argument("--full", action="store_true", help="Extend original 4N enumeration only")
    args = cli.parse_args()
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        cli.error("Use python3 -IBS -Werror tests.py")
    if args.full and args.suite not in {"all", "original"}:
        cli.error("--full extends the original test only")
    initial = inventory(args.pin)
    if args.suite in {"all", "original"}:
        original(args.full)
    for suite, (script, args_for_script, expected) in CASES.items():
        if args.suite in {"all", suite}:
            output = capture(script, *args_for_script)
            if output != expected:
                raise ValueError(f"Unexpected {suite} result {output!r}")
            print(output, end="")
    inventory(initial)
    print("inventory", initial, sep="\t")


if __name__ == "__main__":
    main()
