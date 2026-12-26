"""Identity and integrity checks for the two historical lifecycle schedules."""
from hashlib import sha256
import json
from pathlib import Path

if __package__:
    from .frozen import lifecycle_receipt as receipt
else:
    from frozen import lifecycle_receipt as receipt

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "evidence"
INDEX = {
    "pilot": "2948232890b7ce983afe1d47c5f8f8727aa057f0ed2cfd7cf9e48f0e12ba2d5d",
    "links16": "f7bb9ae801ffbbedd65d7aed66dac3785f50b4dd9f0edbc2e2dac764d045a990",
}
PROGRAMS = {
    "binary": "b9124848e18129df4735caefe95c33ff142ecab4714a9d3a4d5dee324170c833",
    "driver": "9511dfeb40243f841107e920b37ee1ad90cf487efa6c93f575d3640558af5ce8",
    "jena": "7c181bf1f1682e237d6fbc30b96f040dd2424cb5a98eea77bf3b63462a8aac35",
}
FROZEN = {
    "lifecycle_receipt.py": "334e0244c9144d17a2f977abad4de594d25a86a9f1982094807a6c1c34bb087a",
    "lifecycle_tail.py": "70010fb76bdd0d539521fe1920d4a98221bfd0432ccf808db0994086d794e4d0",
    "gates.py": "3e79aa5d58e8c2920f15a02f8aa54d7d6109febd04c8292a99160833085b26cb",
}
ENDPOINTS = "08bcdec4f67d51bae06bccc230fc6c99526255f8960aed44a3d1000be6fb6bda"
REVISION = "a95d90d391b1e7301bb6f389ec0053b24130f59e"
V2 = "triplelight-lifecycle-v2"
SCHEMA = "q67-wal-public-v1"
PUBLIC = {
    "manifest": "0c884ca05d7b792d94a067fb146c0cdfb75d0e49740510888894b2f912003edc",
    "pilot": "de8480854e60922c0589011749b8abdd4dabad30bd1cc464383af0eceb95766b",
    "links16": "8c5217cae3e8b768700d4a0123e0a4e349db50b297ca341e423b291a189e6a03",
}
same = receipt.same


def digest(data):
    return sha256(data).hexdigest()


def pretty(data):
    """Original wrapper encoding, including its final newline."""
    return (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def checked(path, pin):
    receipt.require(path.is_file() and not path.is_symlink(), "missing or linked evidence")
    data = path.read_bytes()
    same(digest(data), pin, f"changed {path.name}")
    return data


def metadata():
    for name, pin in FROZEN.items():
        checked(HERE / "frozen" / name, pin)
    manifest = receipt.parse(checked(EVIDENCE / "manifest.json", PUBLIC["manifest"]))
    same(manifest["schema"], SCHEMA, "bundle schema")
    same(sorted(manifest["runs"]), sorted(INDEX), "missing schedule")
    return manifest["runs"]


def bind(name, meta, report):
    """Recheck public links to the original external index and release."""
    plan, index = meta["schedule"], meta["index"]
    before, execution = meta["before"], meta["execution"]
    same(digest(pretty(index)), INDEX[name], "original index")
    same(digest(pretty(plan)), index["files"]["schedule.json"], "original schedule")
    same(plan["preset"], name, "preset")
    same(plan["revision"], REVISION, "revision")
    same(plan["min_completed"], 300, "coverage threshold")
    same(report["sha256"], PROGRAMS, "engine, driver or Jena launcher")
    same(report["sha256"], before["programs"], "program bindings")
    same(report["collector_sha256"], before["tools"]["lifecycle.py"], "collector")
    same(report["boot"], before["boot"], "receipt boot")
    same(report["boot"], execution["boot"], "execution boot")
    same(report["protocol"], plan.get("protocol", V2), "protocol")
    same(report["settings"], plan["settings"], "settings")
    same(report["order"], plan["order"], "order")
    same(report["triples"], plan["cost"].get("triples_per_store", 102000), "volume")
