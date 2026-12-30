"""Restore the original 36-file Linux route collector under a fresh path."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
KIT = "28ef2e3d65f22dc0cb463e8811a2af42244fd9ee464656ad8348e49da18ec565"
BASE = "6852e753811dfe0a5407c6eb74647ffe7bccda6824f1c4a2f689277a22667c24"
INDEX = "161f9becaf9c109693ab295397c01f81848d7d3616d2fb8be38b780a14c1b557"
BORROWED = {
    "eligibility.csv": "incidence-wd-01/evidence/eligibility.csv",
    "references/check.py": "wd-linux-crj-01/secondary/check.py",
    "references/secondary.json": "wd-linux-crj-01/secondary/secondary.json",
    "references/pairs.json": "wd-hdt-pairs/registration.json",
    "references/witness.json": "wd-hdt-witness/registration.json",
    "references/supplement.json": "wd-hdt-witness/supplement.json",
}
LOCAL = set(
    "README.md METHODS.md restore.py verify.py verify.sh projection.py build.sh "
    "worker.patch worker.sha256 collector/SHA256SUMS".split()
)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path, pin=None, limit=1 << 20):
    require(
        path.is_file() and not path.is_symlink() and path.stat().st_size <= limit,
        "missing, linked or oversized " + path.name,
    )
    data = path.read_bytes()
    require(len(data) <= limit and (pin is None or sha256(data).hexdigest() == pin),
            "changed " + path.name)
    return data


def entries(raw):
    result = {}
    for line in raw.decode("ascii").splitlines():
        h, key = line.split("  ")
        require(re.fullmatch("[0-9a-f]{64}", h), "invalid digest")
        require(re.fullmatch("[a-zA-Z0-9_./-]+", key) and key not in result
                and not {"", ".", ".."}.intersection(key.split("/")), "unsafe path")
        result[key] = h
    return result


def verify_tree(root, files):
    parents = {parent.as_posix() for key in files for parent in Path(key).parents}
    for name in sorted(parents):
        folder = root / name
        require(not folder.is_symlink() and folder.is_dir(), "unsafe directory " + name)
        for path in folder.iterdir():
            rel = path.relative_to(root).as_posix()
            require(rel in parents or rel in files, "extra file " + rel)
    for key, pin in files.items():
        read(root / key, pin, 16 << 20)


def archive():
    raw = read(HERE / "collector/SHA256SUMS", KIT)
    pins = entries(raw)
    require(len(pins) == 36 and set(BORROWED) <= pins.keys(), "collector count")
    names = LOCAL | {"collector/" + k + ".in" for k in pins.keys() - BORROWED.keys()}
    committed = read(HERE / "SHA256SUMS")
    release = entries(committed)
    require(release.keys() == names, "release inventory")
    verify_tree(HERE, release | {"SHA256SUMS": sha256(committed).hexdigest()})
    return raw, pins


def materials(results):
    raw, pins = archive()
    files = {"SHA256SUMS": raw}
    for name, pin in pins.items():
        source = (results / BORROWED[name] if name in BORROWED
                  else HERE / "collector" / (name + ".in"))
        require(source.resolve() == source, "linked collector input " + name)
        data = read(source)
        if name == "tests.py":
            # The repository template omits the archive's final blank line.
            data += b"\n"
        require(sha256(data).hexdigest() == pin, "collector digest " + name)
        files[name] = data
    require(sha256(files["origin.sha256"]).hexdigest() == BASE, "parent collector")
    return files


def verify(target):
    files = entries(read(target / "SHA256SUMS", KIT))
    verify_tree(target, files | {"SHA256SUMS": KIT})


def stage(results, target):
    files = materials(results)
    require(not target.resolve().is_relative_to(HERE), "choose a separate destination")
    target.mkdir(mode=0o700)
    for name, data in files.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with path.open("xb") as out:
            out.write(data)
    verify(target)


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path)
    cli.add_argument("--results", type=Path, default=HERE.parent)
    args = cli.parse_args()
    stage(args.results.resolve(strict=True), args.destination)
    print("Restored 36 inputs plus SHA256SUMS", KIT)


if __name__ == "__main__":
    main()
