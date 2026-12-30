"""Rebuild all tables. Optionally replay the historical holder projections."""

import argparse
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import audit
from negative import regressions
import receipts as r
from tables import reports


def release():
    lines = (r.ROOT / "SHA256SUMS").read_text(encoding="ascii").splitlines()
    expected = set()
    for line in lines:
        digest, name = line.split("  ")
        r.check(
            re.fullmatch(r"(?:evidence/)?[A-Za-z0-9][A-Za-z0-9_.-]*", name)
            and name not in expected,
            "inventory entry",
        )
        r.pinned(r.ROOT / name, digest)
        expected.add(name)
    required = {
        str(p.relative_to(r.ROOT))
        for p in r.ROOT.rglob("*")
        if p.is_file() and p.name != "SHA256SUMS" and "__pycache__" not in p.parts
    }
    r.check(required == expected, "release inventory")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wd", type=Path, default=r.ROOT.parent / "incidence-wd-01")
    parser.add_argument("--source", type=Path, help="sealed bounded campaign data directory")
    parser.add_argument("--previous", type=Path, help="sealed historical campaign data directory")
    args = parser.parse_args()
    if bool(args.source) != bool(args.previous):
        parser.error("--source and --previous must be supplied together")
    release()
    before, old, refs = r.prior(args.wd)
    after, new = r.load_caps()
    audit.validate(before, old, after, new, refs)
    output = reports(before, old, after, new)
    for name, value in output.items():
        r.check((r.ROOT / (name + ".tsv")).read_bytes() == value, f"changed {name}")
    checks = regressions(after, new, refs)
    if args.source:
        r.check_holders(args.source, args.previous, before, old, refs)
        print("Both sealed holder projections agree, including cross-campaign typed answer groups.")
    attempted = sum(row["issued"] for rows in new for row in rows)
    ok = sum(row["status"] == "ok" for rows in new for row in rows)
    print(
        f"Caps verified. {attempted} attempted, {4 * r.N - attempted} unissued, {ok} delivered. "
        f"{len(output)} tables rebuilt, {checks} mutations rejected."
    )


if __name__ == "__main__":
    main()
