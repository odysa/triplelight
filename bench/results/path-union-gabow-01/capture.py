"""Pins and portable records for the K/G crossover. No service is started here."""

from hashlib import sha256
import json
import lzma
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
KIT = HERE / "kit"
SOURCE = HERE.parent / "path-union-gabow-source-01"
RECORD = "169ca05ad920325d5ed63eb2d737ac8701bf4f1fa6df86c9d18e788e415d326a"
SEAL = "2f5a82f4c24f28a9a7aeb118712be8c55785559bddfe7add629c95d1aed0226d"
RECEIPT = "8c304b1ee3b1ed7e9eba8d01a38a73a2ebaa509d0b1b117d1bd5ed10a01e4a34"
REPORT = "079303abcb363a31d47810f1bce768a95cfb10b31ba136dbf0c7cb420127e13b"
PRODUCER = "969795f1323fab6b0f09e05c8e848dee92e28b09a712c5b9a0feb510b98a6bd2"
IDENTITY = "cc86cbb2f8411b82dc390e4449e85351106ec343fb05e4bbd574f35e1f029836"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def pinned(path, expected):
    require(path.is_file() and not path.is_symlink(), "file type")
    raw = path.read_bytes()
    require(digest(raw) == expected, "digest mismatch for " + path.name)
    return raw


def source(folder):
    return json.loads(pinned(folder / "identity.json", IDENTITY))


# Authenticate the original executable protocol before importing it.
for entry in pinned(KIT / "SHA256SUMS", PRODUCER).decode().splitlines():
    checksum, name = entry.split("  ")
    pinned(KIT / name, checksum)

sys.path.insert(0, str(KIT))
import protocol as protocol
import report as report
from suite import wire


def portable_bins(binaries):
    # Never place a machine path in a replay plan.
    return {build: {api: {"path": build + "/" + label, "sha": binaries[build][api]}
                    for api, label in protocol.APIS.items()} for build in ("k", "g")}


def verify_metadata(meta, identity):
    require(meta["source"] == IDENTITY and meta["kit"] == PRODUCER and meta["seal"] == SEAL
            and meta["receipt"] == RECEIPT and meta["report"] == REPORT, "archival pins")
    history = meta["provenance"]
    require(history["base"] == identity["base"]
            and history["incremental"] == identity["delta"]["sha256"], "source base or delta")
    for i, arm in enumerate("KG"):
        data = identity["variants"][arm]
        require(history["cumulative"][arm] == data["patch_sha256"]
                and history["sources"][arm] == {"checked": "twenty_files", "sha": data["overlay_sha256"]}
                and protocol.sha(KIT / f"{arm}.sha256") == data["overlay_sha256"], "overlay " + arm)
        require(history["histories"][i] == {"sha": data["patch_sha256"], "bytes": data["patch_bytes"]},
                "cumulative patch " + arm)
    anchor = history["histories"][2]
    require(anchor["sha"] == IDENTITY and anchor["source_sha256"] ==
            {arm: identity["variants"][arm]["source_sha256"] for arm in "KG"}, "642-file manifests")
    bins = meta["binaries"]
    require(set(bins) == set("kg") and all(set(group) == set(protocol.APIS) for group in bins.values()),
            "binary assignments")
    values = {h for pair in bins.values() for h in pair.values()}
    require(len(values) == 4 and all(re.fullmatch("[0-9a-f]{64}", h) for h in values), "program pins")


def decompress(blob):
    reader = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=16 << 20)
    raw = reader.decompress(blob, (3 << 20) + 1)
    require(len(raw) <= 3 << 20 and reader.eof and not reader.unused_data, "capture archive framing")
    return raw


def read(folder):
    meta = protocol.read(pinned(folder / "record.json", RECORD))
    raw = decompress((folder / "readings.json.xz").read_bytes())
    require(meta["readings"] == digest(raw), "readings commitment")
    data = protocol.read(raw)
    require(digest(wire(data["acquisition"])) == RECEIPT and digest(wire(data["report"])) == REPORT,
            "original report or receipt")
    return meta, data
