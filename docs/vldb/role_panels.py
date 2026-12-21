"""Check compressed receipt panels in memory, without unpacking paths to disk."""

from collections import Counter
import gzip
import json
from pathlib import Path

from . import role_recovery
from .role_archive import FIELDS
from .role_costs import require
from .role_prices import digest


RETIREMENT = "b943dc01310e3e18a88b0c6d51d49bd20498713733df44f9fb9602e7644f40e5"


class Entry:
    """The small byte-reading interface used by both generations of audit."""

    def __init__(self, files, name=""):
        self.files = files
        self.name = name

    def __truediv__(self, part):
        return Entry(self.files, f"{self.name}/{part}" if self.name else str(part))

    def __str__(self):
        return self.name

    def read_bytes(self):
        return self.files[self.name].encode()

    def is_file(self):
        return self.name in self.files


def prior():
    raw = role_recovery.ARCHIVE.read_bytes()
    require(digest(raw) == RETIREMENT, "different retirement archive")
    ledger = json.loads(gzip.decompress(raw))
    require(ledger["sources"] == role_recovery.SOURCES, "earlier reader mismatch")
    files = {}
    for key, panel in ledger["panels"].items():
        if key.split("/", 1)[0] not in ("retire", "one"):
            continue
        role_recovery.check(key, panel)
        files[key + "/plan.json"] = panel["plan"]
        for i, fields in enumerate(panel["attempts"]):
            require(fields.keys() == set(FIELDS), "missing earlier output")
            files.update({f"{key}/{i}/{k}": text for k, text in fields.items()})
    return Entry(files)


def unpack(raw, expected):
    require(digest(raw) == expected["sha256"] and len(raw) == expected["bytes"],
            "different panel bytes")
    data = json.loads(gzip.decompress(raw))
    files = data["files"]
    require(data.keys() == {"schema", "files"} and data["schema"] == "role-receipts-v1",
            "unknown receipt format")
    n = len(json.loads(files["plan.json"])["jobs"])
    names = {"plan.json"} | {f"{i}/{key}" for i in range(n) for key in FIELDS}
    require(files.keys() == names and expected["jobs"] == n and
            len(files) == expected["files"] and all(type(x) is str for x in files.values()),
            "different attempt inventory")
    return files


def load(root, checksum, names):
    root = Path(root)
    index = (root / "index.json").read_bytes()
    require(digest(index) == checksum, "receipt manifest checksum")
    manifest = json.loads(index)
    require(manifest["schema"] == "role-index-v1" and
            manifest["panels"].keys() == {f"{name}.json.gz" for name in names} ==
            {p.relative_to(root).as_posix() for p in root.rglob("*.json.gz")},
            "unregistered receipt panels")
    totals = Counter()
    files = {}
    for key, meta in manifest["panels"].items():
        require(set(meta) == {"bytes", "files", "jobs", "sha256"}, "manifest fields")
        capture = unpack((root / key).read_bytes(), meta)
        totals.update({k: meta[k] for k in ("jobs", "files", "bytes")})
        panel = key.removesuffix(".json.gz")
        files.update({f"{panel}/{k}": text for k, text in capture.items()})
    require(manifest["totals"] == dict(totals), "archive total mismatch")
    return Entry(files)
