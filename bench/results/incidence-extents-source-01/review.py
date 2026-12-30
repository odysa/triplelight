"""Replay a locally acquired control and compare deterministic evidence only."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare import inventory, pinned, require, restore, small

AUDIT = "48e7a543fc70f7efd8032c2ace2064c6453d9ef05431542bd836be53b96849a4"
CAPTURE = "b002eb09d1fb7964bb2db12efdb0f91dfe9d81ac0e61f50544a279e87afd3e65"


def stable(proof):
    """Remove only fields affected by machine, build, usage or allocation."""
    registration = proof["registration"].copy()
    del registration["worker"], registration["platform"]
    skip = {"registration.json", *(name + ".json" for name in proof["footers"])}
    seals = {
        k: v
        for k, v in proof["seal"].items()
        if k not in skip and not k.endswith(".usage")
    }
    return registration, proof["summary"], proof["footers"], seals


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("profile", choices=["tiny", "all"])
    p.add_argument("directory", type=Path)
    p.add_argument("seal")
    p.add_argument("worker")
    p.add_argument("release", type=Path, help="sibling incidence-extents-01")
    p.add_argument("output", type=Path)
    p.add_argument(
        "--history", type=Path, help="root of the public bench/results directory"
    )
    args = p.parse_args()
    kit = args.release.resolve(strict=True)
    run = args.directory.resolve(strict=True)
    target = args.output.resolve()
    for path in (kit, run, Path(__file__).resolve().parent):
        require(
            not target.is_relative_to(path), "use a fresh external review directory"
        )

    pinned(kit / "anchors.json", inventory()["anchors.json"])
    pinned(kit / "capture.py", CAPTURE)
    pinned(kit / "audit.py", AUDIT)
    profile = args.profile
    seals = small(kit / "seals.tsv").decode("ascii").splitlines()
    pins = [line.split()[1] for line in seals if line.split()[0] == profile]
    require(len(pins) == 1, "missing or ambiguous released profile")
    reference = kit / (profile + ".json")
    target.mkdir()
    options = ["--profile", profile]
    if args.history is not None:
        options += ["--history", args.history.resolve(strict=True)]
    py = [sys.executable, "-IBS", "-Werror"]
    published = subprocess.check_output(
        [*py, kit / "audit.py", reference, pins[0], *options]
    )
    require(published == small(kit / (profile + ".md")), "historical result drift")
    replay = target / "replay.json"
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        source = Path(tmp) / "acquisition"
        restore(source)
        err = target / "replay.err"
        with replay.open("xb") as out, err.open("xb") as log:
            subprocess.run(
                [*py, source / "control.py", "replay", run, args.seal],
                stdout=out,
                stderr=log,
                check=True,
            )
        require(small(err) == b"", "unexpected replay diagnostic")
    result = target / (profile + ".json")
    subprocess.run(
        [*py, kit / "capture.py", run, args.seal, args.worker, replay, result],
        check=True,
    )
    text = subprocess.check_output([*py, kit / "audit.py", result, args.seal, *options])
    require(
        stable(json.loads(small(result))) == stable(json.loads(small(reference))),
        "deterministic commitments differ from published result",
    )
    (target / (profile + ".md")).write_bytes(text)
    print(f"Verified {profile} against the published six-order commitments.")


if __name__ == "__main__":
    main()
