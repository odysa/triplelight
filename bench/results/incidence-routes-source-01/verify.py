"""Check the collector, expected campaign and existing worker source dependency."""

import argparse
from copy import deepcopy
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import restore
from restore import read, require
import projection

DESIGN = "f9a6347745c5230dddd551f8d0405399b8fa10d1ec80bff3c924ff5b01000b9e"


def campaign(folder):
    index = json.loads(read(folder / "index.json", restore.INDEX))
    for name, pin in index.items():
        read(folder / name, pin)
    data = read(folder / "campaign.json.gz", index["campaign.json.gz"])
    return json.loads(gzip.decompress(data))["design"]


def enrolled(policy, design):
    # The original validator allows other, valid study designs. This
    # release fixes a single one of those designs and both executable pins.
    policy.validate(design)
    require(design["kit"] == restore.KIT and design["source_collector"] == restore.BASE,
            "wrong collector lineage")
    require(sha256(policy.c.packed(design)).hexdigest() == DESIGN, "wrong enrollment")


def challenge(policy, design):
    enrolled(policy, design)
    values = []
    for section, key, value in (
        ("treatment", "variant", "domain-memo"),
        ("treatment", "trace", True),
        ("limits", "timeout", 61),
        ("binaries", "ids", "0" * 64),
        ("prior", "sha256", "0" * 64),
    ):
        copy = deepcopy(design)
        copy[section][key] = value
        values.append(copy)
    copy = deepcopy(design)
    copy["jobs"].reverse()
    values.append(copy)
    for case in values:
        try:
            enrolled(policy, case)
        except ValueError:
            continue
        raise ValueError("changed enrollment admitted")
    print("Verified the public design and rejected six altered enrollments.")


def check(folder, args):
    restore.stage(args.results.resolve(strict=True), folder)
    sys.path.insert(0, str(folder))
    import controls

    require(controls.c.kit() == restore.KIT, "inconsistent historical hash")
    require(len(controls.c.roster()) == 2658, "incomplete roster")
    if args.result is not None:
        challenge(controls, campaign(args.result))
    if not args.quick:
        for script in ("origin.py", "wire_tests.py", "tests.py"):
            subprocess.run(
                [sys.executable, "-IBS", "-Werror", folder / script], check=True
            )
        if args.result is not None:
            for script, mode in (("public.py", ["replay"]), ("audit.py", [])):
                subprocess.run(
                    [sys.executable, "-IBS", "-Werror", folder / script, *mode,
                     args.result, "--index", restore.INDEX],
                    check=True,
                )
    restore.verify(folder)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=restore.HERE.parent)
    parser.add_argument("--result", type=Path, help="released route evidence directory")
    parser.add_argument("--stage", type=Path, help="retain a fresh collector here")
    parser.add_argument("--quick", action="store_true", help="skip simulated campaigns")
    args = parser.parse_args()
    if args.result is not None:
        args.result = args.result.resolve(strict=True)
    restore.archive()
    projection.ancestor(args.results.resolve(strict=True))
    projection.projection()
    if args.stage:
        check(args.stage, args)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            check(Path(tmp) / "collector", args)
    print("Verified the exact collector and worker reconstruction inputs.")


if __name__ == "__main__":
    main()
