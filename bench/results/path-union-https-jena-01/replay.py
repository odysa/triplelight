"""Verify strict supplemental evidence against the five published HTTPS acquisitions."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
import capture
import checks
import policy
from controls import HERE, controls, digest, require


def inventory():
    names = "README.md audit.py capture.py cases.tsv checks.py controls.py coverage.tsv ledger.tsv policy.py replay.py verify.sh"
    lines = []
    for name in names.split():
        path = HERE / name
        require(path.is_file() and not path.is_symlink(), "packet file type")
        lines.append(f"{digest(path.read_bytes())}  {name}\n")
    require("".join(lines).encode() == (HERE / "SHA256SUMS").read_bytes(), "sealed file list")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--results", type=Path, default=HERE.parent, help="sibling root")
    cli.add_argument("--original", type=Path, help="also compare private long-run files if available")
    cli.add_argument("--restore", type=Path, help="emit the long-budget driver and plan into a fresh folder")
    args = cli.parse_args()
    inventory()
    c = controls(args.results.resolve())
    kit, packet, answers = capture.rebuild(c, policy, (HERE / "ledger.tsv").read_bytes().decode())
    checks.check(c, packet)
    tables = audit.evaluate(c, answers)
    for filename, data in tables.items():
        require(data == (HERE / filename).read_bytes(), "derived ledger " + filename)
    if args.original:
        capture.originals(c, args.original.resolve(), packet, kit)
    if args.restore:
        capture.restore(c, kit, args.restore)
    print("Both Jena receipts, 14,144 native assignments and negative controls verified")
    print(tables["cases.tsv"].decode(), end="")


if __name__ == "__main__":
    main()
