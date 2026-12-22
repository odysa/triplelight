"""Authenticate the exact capture before decoding it. Never extract paths from the tar."""

from hashlib import sha256
import gzip
import json
from pathlib import Path
import re
import tarfile


PRIMARY = Path(__file__).resolve().parents[3] / "results" / "unified-scale-01"
RELEASE = PRIMARY.with_name("unified-stream-01")
INVENTORY = "extra.inventory"
TRACE = "extra/trace"
RAW = "345106207391c9437566073f9bec2cff40958cba3cd827086c2d4e8d149186c6"
INDEX = "17d8b2afc449fb38b1509a17bba92b5aed31e85494bd639c56695c5a4844fc1b"
PUBLIC = "96950ecec4e5c13efb9a465e6c0722c5a0bc838d42e6075a0e9ea5abdaccdda2"
PRIMARY_RAW = "586f9c0da50a82d9c56792c95ea06f19cd99bff4acf5cb4344600bcc6e8d881a"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def inventory(raw):
    require(digest(raw) == INDEX, "different inventory")
    index = json.loads(raw)
    require(len(index) == 181, "inventory length")
    return index


def present(index):
    return {path for path, row in index.items() if row["included"]}


def verify_member(raw, name, info):
    require(
        len(raw) == info["bytes"] and digest(raw) == info["sha256"],
        f"identity of {name}",
    )


def normalize(tar):
    """Produce a portable manifest and every included file. Only the hostname changes."""
    require(digest(tar.read_bytes()) == RAW, "different private capture")
    with tarfile.open(tar, "r:gz") as src:
        manifest = src.extractfile(INVENTORY).read()
        identity = inventory(manifest)
        expected = present(identity)
        members = src.getmembers()
        require(
            len(members) == len(expected) + 1
            and all(m.isfile() for m in members)
            and {m.name for m in members} == {INVENTORY, *expected},
            "private members",
        )
        files = {INVENTORY: manifest.decode()}
        for name in expected:
            raw = src.extractfile(name).read()
            verify_member(raw, name, identity[name])
            if name == TRACE:
                files[name] = raw.hex()
                continue
            text, changed = re.subn(
                r"^Linux [^ /\n]+\.internal ", "Linux $HOST ", raw.decode()
            )
            require(changed == int(name == "kernel"), "unexpected redaction")
            require("/home/" not in text and ".internal" not in text, "private path")
            files[name] = text
    return json.dumps(files, sort_keys=True, separators=(",", ":")).encode()


def publish(tar, target):
    payload = normalize(tar)
    require(digest(payload) == PUBLIC, "unexpected normalization")
    with target.open("xb") as dest:
        dest.write(gzip.compress(payload, mtime=0))


def read_packet(path):
    raw = gzip.decompress(path.read_bytes())
    require(digest(raw) == PUBLIC, "different publication")
    files = json.loads(raw)
    index = inventory(files.pop(INVENTORY).encode())
    require(files.keys() == present(index), "public members")
    files[TRACE] = bytes.fromhex(files[TRACE])
    for name, contents in files.items():
        if name == "kernel":
            require(contents.startswith("Linux $HOST "), "unredacted kernel")
        else:
            verify_member(
                contents if name == TRACE else contents.encode(), name, index[name]
            )
    return files, index


def primary():
    raw = gzip.decompress((PRIMARY / "receipts.json.gz").read_bytes())
    require(digest(raw) == PRIMARY_RAW, "changed primary evidence")
    return json.loads(raw)


if __name__ == "__main__":
    from argparse import ArgumentParser

    options = ArgumentParser(description=__doc__)
    options.add_argument("private_capture", type=Path)
    options.add_argument("new_packet", type=Path)
    args = options.parse_args()
    publish(args.private_capture, args.new_packet)
