"""Verify local evidence, regenerate the report and optionally compare fan probes."""

import argparse
import csv
import hashlib
from itertools import product
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def inventory():
    required = {
        "README.md",
        "PROBES.md",
        "SPACE.md",
        "pathbits.py",
        "checks.py",
        "access.py",
        "verify.py",
        "verify.sh",
        "report.json",
    }
    for text in (HERE / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        digest, name = text.split("  ", 1)
        if name not in required:
            raise ValueError(f"Unknown or duplicated file {name}")
        if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Changed file {name}")
        required.remove(name)
    if required:
        raise ValueError(f"Missing manifest entries {sorted(required)}")


def probes(table, counts):
    fields = [
        "api",
        "arm",
        "case",
        "predicted_calls",
        "predicted_early_hits",
        "predicted_probes",
        "observed_probes",
        "error",
        "shape_match",
    ]
    expected = {}
    for api, arm, n, swap in product(
        ("http", "ids"), ("G", "K"), (32, 128, 512, 1024), (False, True)
    ):
        case = f"fan{n:04d}" + ("_swapped" if swap else "")
        calls, shortcuts, physical = counts(n, arm, swap)
        expected[api, arm, case] = list(
            map(str, (calls, shortcuts, physical, physical, 0, 1))
        )
    with table.open(encoding="utf-8", newline="") as stream:
        rows = csv.reader(stream, delimiter="\t")
        if next(rows) != fields:
            raise ValueError("Unexpected probe table schema")
        for row in rows:
            key = tuple(row[:3])
            if expected.pop(key, None) != row[3:]:
                raise ValueError(f"Unexpected or mismatched diagnostic {key}")
    if expected:
        raise ValueError("Missing diagnostic rows")


def main():
    if not __debug__:
        raise SystemExit("Enable assertions for this replay.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probes", type=Path, help="Optional companion probes.tsv")
    args = parser.parse_args()
    inventory()
    sys.path.insert(0, str(HERE))
    import access
    import checks

    report = dict(algorithm=checks.core(), access=access.verify())
    actual = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("ascii")
    if actual != (HERE / "report.json").read_bytes():
        raise ValueError("Offline report did not reproduce")
    print("Reproduced report.json and verified all nine files")
    if args.probes:
        probes(args.probes, access.fan_counts)
        print("Matched all 32 fan diagnostic rows")


if __name__ == "__main__":
    main()
