"""Restore standalone historical incidence sources and the numeric scan comparator."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

KIT = Path(__file__).resolve().parent
BASE = KIT.parent / "incidence-joins-01"
CATALOG = "0a3359dea6ec7b16cd2ec5e507e9d63ac09e881d51687c6db90568c8d10acd6a"


def need(ok, why):
    if not ok:
        raise ValueError(why)


def digest(data):
    return sha256(data).hexdigest()


def checked(path, expected):
    need(path.is_file() and not path.is_symlink(), f"missing or linked file {path}")
    raw = path.read_bytes()
    need(digest(raw) == expected, f"SHA-256 mismatch {path}")
    return raw


def inventory():
    catalog = json.loads(checked(KIT / "receipts.json", CATALOG))
    receipts = {}
    for name, info in catalog.items():
        pins = KIT / "manifests" / (name + ".sha256")
        lines = checked(pins, info["sorted_receipt_sha256"]).decode().splitlines()
        files = {key: pin for pin, key in (line.split("  ", 1) for line in lines)}
        need(len(files) == info["files"] and list(files) == sorted(files), "inventory ordering")
        # The original shell glob expanded top-level files before subdirectories.
        original = sorted(files, key=lambda key: (key.count("/"), key))
        data = "".join(f"{files[key]}  {key}\n" for key in original).encode()
        need(digest(data) == info["original_receipt_sha256"], f"original manifest for {name}")
        patch = None
        if "patch_sha256" in info:
            patch = checked(KIT / "patches" / (name + ".patch"), info["patch_sha256"])
        receipts[name] = (files, data, patch)
    return receipts


def read_tree(folder, expected):
    need(folder.is_dir() and not folder.is_symlink(), f"missing or linked directory {folder}")
    actual = set()
    for path in folder.rglob("*"):
        need(not path.is_symlink(), f"linked member {path}")
        if not path.is_dir():
            actual.add(str(path.relative_to(folder)))
    need(actual == set(expected), f"unexpected members of {folder}")
    return {name: checked(folder/name, pin) for name, pin in expected.items()}


def validate(output, receipts=None):
    receipts = inventory() if receipts is None else receipts
    need({p.name for p in output.iterdir()} == set(receipts), "unexpected output roots")
    result = {}
    for name, (files, original, _) in receipts.items():
        pin = digest(original)
        read_tree(output/name, {**files, "SHA256SUMS": pin})
        result[name] = pin
    return result


def restore(base, output):
    base = base.resolve(strict=True)
    need(not output.is_symlink(), "linked output")
    output = output.resolve()
    need(not output.is_relative_to(base) and not output.is_relative_to(KIT),
         "output must be outside the base and history kit")
    receipts = inventory()
    baseline = read_tree(base/"src", receipts["src12"][0])
    comparator = read_tree(base/"six", receipts["compare"][0])
    output.mkdir(mode=0o700)
    for name, (files, original, patch) in receipts.items():
        folder = output/name
        folder.mkdir()
        # Copy only the target inventory. Later additions absent from an
        # older tree need neither deletion patches nor edits to the base.
        inputs = comparator if name == "compare" else baseline
        for relative in files:
            path = folder/relative
            path.parent.mkdir(exist_ok=True, parents=True)
            if relative in inputs:
                with path.open("xb") as target:
                    target.write(inputs[relative])
        if patch:
            subprocess.run(["patch", "-s", "-f", "-F", "0", "-p1"], cwd=folder,
                           input=patch, check=True, env={**os.environ, "LC_ALL": "C"})
        if name == "compare":
            (folder/"verify.sh").chmod(0o700)
        read_tree(folder, files)
        with (folder/"SHA256SUMS").open("xb") as target:
            target.write(original)
    return validate(output, receipts)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("output", type=Path)
    parser.add_argument("--base", type=Path, default=BASE, help="directory containing src and six")
    parser.add_argument("--check", action="store_true", help="verify an existing restored tree only")
    args = parser.parse_args()
    stamps = validate(args.output) if args.check else restore(args.base, args.output)
    for name, pin in sorted(stamps.items()):
        print(f"{pin}  {name}/SHA256SUMS")


if __name__ == "__main__":
    main()
