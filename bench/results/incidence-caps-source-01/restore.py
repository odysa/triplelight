"""Reconstitute a frozen 29-file WDBench collector from public inputs."""

from hashlib import sha256
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
COLLECTOR = "6852e753811dfe0a5407c6eb74647ffe7bccda6824f1c4a2f689277a22667c24"
WORKER = "d0d7b7f4ca4bdbbef479f79b99032350f9c150e4116f6ec6be114f1bedde5fb0"
TREE = "b0c7652b516b9849fc7a10ed20bdb91364f18807"
BORROWED = {
    "eligibility.csv": "incidence-wd-01/evidence/eligibility.csv",
    "references/check.py": "wd-linux-crj-01/secondary/check.py",
    "references/secondary.json": "wd-linux-crj-01/secondary/secondary.json",
    "references/pairs.json": "wd-hdt-pairs/registration.json",
    "references/witness.json": "wd-hdt-witness/registration.json",
    "references/supplement.json": "wd-hdt-witness/supplement.json",
}
LOCAL = {
    "README.md",
    "PROTOCOL.md",
    "restore.py",
    "verify.py",
    "verify.sh",
    "collector/SHA256SUMS",
}
if not __debug__:
    raise RuntimeError("assertions must be enabled")


def checked(path, limit=1 << 20, pin=None):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("missing, linked or oversized input " + path.name)
    data = path.read_bytes()
    if len(data) > limit or (pin and sha256(data).hexdigest() != pin):
        raise ValueError("changed input " + path.name)
    return data


def read_manifest(raw):
    roster = {}
    for line in raw.decode("ascii").splitlines():
        h, k = line.split("  ")
        if not re.fullmatch("[a-f0-9]{64}", h) or k in roster:
            raise ValueError("invalid digest or duplicate entry")
        if not re.fullmatch(r"[a-zA-Z0-9_./-]+", k) or {"", ".", ".."} & set(
            k.split("/")
        ):
            raise ValueError("unsafe relative path")
        roster[k] = h
    return roster


def inventory(root, names):
    parents = {parent.as_posix() for k in names for parent in Path(k).parents}
    pending = set(names)
    for directory in sorted(parents):
        loc = root / directory
        if loc.is_symlink() or not loc.is_dir():
            raise ValueError("bad source directory " + directory)
        for p in loc.iterdir():
            k = p.relative_to(root).as_posix()
            if k in parents:
                continue
            if k not in pending:
                raise ValueError("extra source entry " + k)
            pending.remove(k)
    if pending:
        raise ValueError("incomplete source inventory")


def contents(results):
    raw = checked(ROOT / "collector/SHA256SUMS", 4096, COLLECTOR)
    pins = read_manifest(raw)
    if len(pins) != 29 or not set(BORROWED) <= pins.keys():
        raise ValueError("wrong collector inventory")
    names = LOCAL | {"collector/" + k + ".in" for k in pins.keys() - BORROWED.keys()}
    outer = read_manifest(checked(ROOT / "SHA256SUMS", 8192))
    if names != outer.keys():
        raise ValueError("unexpected release manifest")
    inventory(ROOT, names | {"SHA256SUMS"})
    for k, h in outer.items():
        checked(ROOT / k, 65536, h)
    files = {"SHA256SUMS": raw}
    for k, h in pins.items():
        path = (
            results / BORROWED[k] if k in BORROWED else ROOT / "collector" / (k + ".in")
        )
        files[k] = checked(path, 512 << 10, h)
    return files


def stage(target, files):
    if target.resolve().is_relative_to(ROOT):
        raise ValueError("choose a destination outside the published sources")
    target.mkdir(mode=0o700)
    for k, b in files.items():
        file = target / k
        file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with file.open("xb") as f:
            f.write(b)
    inventory(target, set(files))
    for k, pin in read_manifest(
        checked(target / "SHA256SUMS", 4096, COLLECTOR)
    ).items():
        checked(target / k, 512 << 10, pin)


def worker(results):
    directory = results / "incidence-latin-tools-01/worker"
    entries = read_manifest(checked(directory / "SHA256SUMS", 4096, WORKER))
    return {k: checked(directory / k, pin=h) for k, h in entries.items()}
