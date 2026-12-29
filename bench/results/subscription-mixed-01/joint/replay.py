"""Verify the supplement and reproduce both JSON files using only the standard library."""

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = (
    "MOMENTS.md",
    "PROOF.md",
    "README.md",
    "audit.py",
    "bounds.py",
    "controls.json",
    "controls.py",
    "discovery.py",
    "geometry.py",
    "inputs.json",
    "inventory.py",
    "moment.py",
    "parity.py",
    "partition.py",
    "replay.py",
    "report.json",
    "strong.py",
)


def check_release(pin):
    manifest = (HERE / "SHA256SUMS").read_bytes()
    digest = sha256(manifest).hexdigest()
    if pin is not None and pin != digest:
        raise ValueError("incorrect SHA256SUMS pin")
    computed = "".join(
        f"{sha256((HERE / name).read_bytes()).hexdigest()}  {name}\n" for name in FILES
    )
    if computed.encode("ascii") != manifest:
        raise ValueError("supplement manifest mismatch")
    return digest


def compare(name, result):
    computed = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if computed != (HERE / name).read_bytes():
        raise ValueError(f"replay differs from {name}")


def main():
    if not __debug__:
        raise RuntimeError("assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pin", help="expected SHA-256 digest of this supplement's SHA256SUMS"
    )
    digest = check_release(parser.parse_args().pin)
    sys.path.insert(0, str(HERE))
    from audit import study
    from controls import run
    from inventory import Archive

    archive = Archive(HERE)
    report = study(archive)
    compare("report.json", report)
    controls = run(archive)
    compare("controls.json", controls)
    models = (*report["mixtures"].values(), *report["roster29"]["variants"].values())
    systems = sum(entry["systems"] for entry in models)
    print(
        f"Verified {len(report['rows'])} rosters and {systems} exact marginal systems."
    )
    print("Verified report.json and controls.json against the replay.")
    print("SHA256SUMS", digest)


if __name__ == "__main__":
    main()
