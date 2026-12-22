"""Publish and authenticate the frozen 100M receipts without private host and home paths."""

from contextlib import contextmanager
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import tarfile
from tempfile import TemporaryDirectory

from scale_policy import require

RAW = "224d44114d4756dfb27a4d8387b98b253535fa76dc8d8bd9b97e9b661e279dc1"
INVENTORY = "489a2455128982427a22c9bab40bff38997889026074c5b105cccbafb71edecd"
PUBLIC = "586f9c0da50a82d9c56792c95ea06f19cd99bff4acf5cb4344600bcc6e8d881a"
WARNINGS = {
    f"result/runs/0{start}-{arm}/scans/{slot}/stderr"
    for start in (0, 1)
    for arm in ("A", "C")
    for slot in range(3)
}
HOME = re.compile(rb"/home/[^/\s]+/")
HOST = re.compile(rb"(?m)^Linux [^ /\n]+[.]internal ")
UNAME = {"kernel", "result/kernel"}
FILE = "scale.inventory"


def digest(raw):
    return sha256(raw).hexdigest()


def index(raw):
    require(digest(raw) == INVENTORY, "unregistered inventory")
    files = json.loads(raw)
    missing = [Path(n).name for n, spec in files.items() if not spec["included"]]
    require(sorted(missing) == ["image"] * 16 + ["rows.bin"], "missing receipts")
    return {name: meta for name, meta in files.items() if meta["included"]}


def content(raw, name, spec):
    require(
        len(raw) == spec["bytes"] and digest(raw) == spec["sha256"],
        f"changed evidence {name}",
    )


def publish(archive, target):
    """Read a fixed, content-addressed inventory. Never extract the private archive."""
    require(digest(archive.read_bytes()) == RAW, "wrong raw capture")
    with tarfile.open(archive, "r:gz") as src:
        manifest = src.extractfile(FILE).read()
        included = index(manifest)
        members = src.getmembers()
        require(
            len(members) == len(included) + 1
            and all(x.isfile() for x in members)
            and {x.name for x in members} == {FILE, *included},
            "raw member set",
        )
        public = {FILE: manifest.decode()}
        for name, spec in included.items():
            raw = src.extractfile(name).read()
            content(raw, name, spec)
            stripped, replaced = HOME.subn(b"$HOME/", raw)
            require(replaced == (2 if name in WARNINGS else 0), "unexpected home path")
            safe, changes = HOST.subn(b"Linux $HOST ", stripped)
            require(changes == int(name in UNAME), "unexpected host path")
            public[name] = safe.decode()
    payload = json.dumps(public, sort_keys=True, separators=(",", ":")).encode()
    require(digest(payload) == PUBLIC, "unexpected normalization")
    with target.open("xb") as dest:
        dest.write(gzip.compress(payload, mtime=0))
    print("public payload", digest(payload))


@contextmanager
def open_packet(folder):
    payload = gzip.decompress((folder / "receipts.json.gz").read_bytes())
    require(digest(payload) == PUBLIC, "changed public payload")
    files = json.loads(payload)
    included = index(files.pop(FILE).encode())
    require(files.keys() == included.keys(), "incomplete public receipt set")
    with TemporaryDirectory() as tmp:
        base = Path(tmp)
        for name, spec in included.items():
            path = Path(name)
            require(not path.is_absolute() and ".." not in path.parts, "unsafe path")
            raw = files[name].encode()
            if name in UNAME:
                require(
                    raw.startswith(b"Linux $HOST ") and not HOST.search(raw), "host"
                )
            elif name not in WARNINGS:
                content(raw, name, spec)
            else:
                require(raw.count(b"$HOME/") == 2 and not HOME.search(raw), "warning")
            if name in ("transfer.sha256", "drivers.sha256", "protocol.json"):
                require(raw == (folder / path).read_bytes(), "registration drift")
            target = base / path
            target.parent.mkdir(exist_ok=True, parents=True)
            with target.open("xb") as out:
                out.write(raw)
        yield base, included


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    publish(args.archive, args.target)
