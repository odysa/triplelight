"""Rebuild both halves of the preregistered training and held-out system trial."""

from collections import Counter
from math import isclose
from pathlib import Path
import re
from shutil import copyfileobj
import tarfile
from tempfile import TemporaryDirectory

from audit import audit, load, require, sha256
from system_report import report

ROOT = Path(__file__).resolve().parents[2] / "results" / "system-mirror-01"
PINS = {
    "registration.json": "b230989a8904031281fb3852eb39f00adb13de59d765fc8c632f44e234771de3",
    "salt": "60be8db51a841256920383cad4b5faf09087925ca55f7559db16e472560798a7",
    "train.tar.gz": "647d34a9fe583a11f03f083e593a33a66552dee841f6cab06f3b63a7147a4ba0",
    "held.tar.gz": "75c18d079de1e17b14daf7091f6289aacb807f438964e1636057b8cdf0f8c71c",
}


def unpack(root, split, tmp):
    """Copy only ordinary receipts from the pinned archive into fresh private files."""
    archive = root / (split + ".tar.gz")
    require(sha256(archive) == PINS[archive.name], "unknown archive")
    with tarfile.open(archive, "r|gz") as rows:
        for entry in rows:
            path = Path(entry.name)
            require(
                path.parts and path.parts[0] == split and ".." not in path.parts,
                "outside campaign",
            )
            if entry.isdir():
                continue
            require(entry.isfile(), "unexpected entry")
            target = tmp / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with rows.extractfile(entry) as source, target.open("xb") as out:
                copyfileobj(source, out)
    return tmp / split


def same(actual, expected):
    """Only geometric contrasts can have platform-specific libm rounding."""
    if type(actual) is not type(expected):
        return False
    if isinstance(actual, dict):
        return actual.keys() == expected.keys() and all(
            same(v, expected[k]) for k, v in actual.items()
        )
    if isinstance(actual, list):
        return len(actual) == len(expected) and all(
            same(x, y) for x, y in zip(actual, expected)
        )
    if isinstance(actual, float):
        return isclose(actual, expected, rel_tol=1e-12)
    return actual == expected


def replay(folder, protocol, schedule, salt, size, family, split):
    require(load(folder / "schedule.json")["salt"] == salt, "unregistered seed")
    record = audit(folder)
    require(
        record["contract"] == schedule["contract"]
        and len(record["results"]) == schedule["launches"],
        "changed experiment",
    )
    require(record["boot"] == protocol["boot"], "restart")
    result = report(record)
    w = result["workload"]
    require(
        (w["family"], str(w["size"]), w["split"]) == (family, size, split),
        "wrong graph",
    )
    require(not result["smoke"], "not a full run")
    remote = load(folder.with_suffix(".json"))
    require(remote.keys() == result.keys(), "report schema")
    for k, value in result.items():
        match = same(value, remote[k]) if k == "latency" else value == remote[k]
        require(match, f"{folder.name} changed {k}")
    return result


def verified(root=ROOT):
    for name in ("registration.json", "salt"):
        require(sha256(root / name) == PINS[name], name)
    protocol = load(root / "registration.json")
    require(
        sha256(root / "sys-campaign-vm") == protocol["script"], "unregistered launcher"
    )
    seed = (root / "salt").read_text().strip()
    require(re.fullmatch("[0-9a-f]{64}", seed), "held seed")
    for split, group in (("train", "training"), ("held", "held")):
        expected = {
            f"{family}-{size}": (family, size)
            for size, families in protocol[group].items()
            for family in families
        }
        with TemporaryDirectory() as d:
            folder = unpack(root, split, Path(d))
            require(
                {p.name for p in folder.iterdir()}
                == set(expected) | {k + ".json" for k in expected},
                "wrong panel",
            )
            for name, (family, size) in sorted(expected.items()):
                result = replay(
                    folder / name,
                    protocol,
                    protocol["inputs"][size],
                    seed if split == "held" else None,
                    size,
                    family,
                    split,
                )
                yield name, result


def counts(reports):
    total = Counter()
    for r in reports.values():
        total.update(r["workers"])
        total["requests"] += r["requests"]["assigned"]
        total["priming"] += r["priming"]["assigned"]
        total["timed"] += sum(row["assigned"] for row in r["samples"])
        for key in ("requests", "priming"):
            total[key + "_ok"] += r[key]["statuses"].get("ok", 0)
    total["diagnostic"] = total["requests"] - total["timed"]
    return total


if __name__ == "__main__":
    print(dict(counts(dict(verified()))))
