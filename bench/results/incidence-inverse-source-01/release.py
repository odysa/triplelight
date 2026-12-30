"""Restore the recorded worker sources from a small allowlisted distribution."""

from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
CORE = ROOT / "core"
ACQUISITION = "2fec102aa6ad45a7ffa17d7b651ce40c1b832dbb527350a3d4ceebf1d5a742a2"
WORKER = "190e10aa01dacd6cddc8e62736e3e70b10830907700819bcf56af3233f59b25b"
BUILD = "487c140ebb893fbbd5549d99bfb79efab4ad998d14a2640d55e2f614b9c6fe31"
TOY = "4583c5b630414c1cb5c1ff8258af71eeeb09226add012a729d2f0e0d7d9c885a"
PUBLIC = set(
    "README.md METHODS.md release.py verify.py verify.sh build.sh replay.py native.json".split()
)
PROOF = set("segments.py routes.py direct.json".split())
if not __debug__:
    raise RuntimeError("assertions required")


def checked(path, limit=1 << 20, pin=None):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("bad file or extent " + str(path))
    data = path.read_bytes()
    if len(data) > limit or (pin is not None and sha256(data).hexdigest() != pin):
        raise ValueError("wrong digest or size " + str(path))
    return data


def manifest(raw, pin=None):
    if pin and sha256(raw).hexdigest() != pin:
        raise ValueError("wrong package digest")
    rows = {}
    for line in raw.decode("ascii").splitlines():
        h, k = line.split("  ")
        if k in rows or not re.fullmatch(r"[0-9a-f]{64}", h):
            raise ValueError("malformed or duplicate entry")
        if not re.fullmatch(r"[-_a-zA-Z0-9.]+(?:/[-_a-zA-Z0-9.]+)?", k) or set(
            k.split("/")
        ) & {".", ".."}:
            raise ValueError("invalid relative name")
        rows[k] = h
    return rows


def files():
    """Return fresh, in-memory copies of the sixteen acquisition inputs and manifest."""
    inner = checked(CORE / "SHA256SUMS", 8192, ACQUISITION)
    core = manifest(inner)
    outer = manifest(checked(ROOT / "SHA256SUMS", 8192))
    children = {"core": set(core) | {"SHA256SUMS"}, "proof": PROOF}
    roster = PUBLIC | {d + "/" + k for d, keys in children.items() for k in keys}
    if set(outer) != roster:
        raise ValueError("source roster")
    for d, names in {"": PUBLIC | {"SHA256SUMS", "core", "proof"}, **children}.items():
        path = ROOT / d
        if (
            path.is_symlink()
            or not path.is_dir()
            or {p.name for p in path.iterdir()} != names
        ):
            raise ValueError("unexpected source entries in " + str(path))
    data = {k: checked(ROOT / k, 65536, h) for k, h in outer.items()}
    if sum(map(len, data.values())) > 512 << 10:
        raise ValueError("oversize source")
    restored = {"SHA256SUMS": inner}
    for k, h in core.items():
        if outer["core/" + k] != h:
            raise ValueError("changed acquisition file " + k)
        restored[k] = data["core/" + k]
    return restored


def stage(out, restored):
    if out.resolve().is_relative_to(ROOT):
        raise ValueError("stage outside the release")
    out.mkdir(mode=0o700)
    for name, data in restored.items():
        with (out / name).open("xb") as f:
            f.write(data)
    (out / "verify.sh").chmod(0o700)
    return staged(out)


def staged(folder):
    raw = checked(folder / "SHA256SUMS", 8192, ACQUISITION)
    for name, h in manifest(raw).items():
        checked(folder / name, 65536, h)
    return ACQUISITION


def native_history():
    """Tie the original native fixture to the exact Rust files, omitting binaries."""
    record = json.loads(checked(ROOT / "native.json", 16384))
    built = record["build"]
    hashes = manifest(built["SHA256SUMS"].encode(), BUILD)
    assert set(hashes) == set(built) - {"SHA256SUMS"} | {"worker", "tests"}
    for k, data in built.items():
        if k != "SHA256SUMS":
            assert hashes[k] == sha256(data.encode()).hexdigest()
    assert hashes["worker"] == WORKER
    assert all(built[k] == "0\n" for k in ("tests.rc", "build.rc", "buildtests.rc"))
    assert "7 passed" in built["tests.log"]
    core = manifest(checked(CORE / "SHA256SUMS", 8192, ACQUISITION))
    assert manifest(built["files"].encode()) == {
        k: h for k, h in core.items() if k.endswith(".rs")
    }
    toy = record["toy"]
    assert manifest(record["toy_index"].encode(), TOY) == {
        "toy01/" + k: sha256(value.encode()).hexdigest() for k, value in toy.items()
    }
    receipt = json.loads(toy["passed.json"])
    assert receipt["exe"] == WORKER
    assert set(receipt["results"]) == {"weave", "adaptive"}
    for mode, v in receipt["results"].items():
        assert v == dict(lanes=25, points=71, invalid_exit=101)
        assert "noncanonical lane" in toy[mode + "-invalid.err"]
    return receipt


def native(folder):
    """Check a fresh worker's native and synthetic test outputs, without executing it."""
    expected = native_history()
    staged(folder / "core")
    worker = sha256(checked(folder / "worker", 32 << 20)).hexdigest()
    assert checked(folder / "worker.sha256", 128) == (worker + "\n").encode()
    assert b"release: 1.100.0\n" in checked(folder / "toolchain", 4096)
    assert b"7 passed; 0 failed" in checked(folder / "tests.log", 16384)
    assert checked(folder / "oracle.json", 4096) == checked(CORE / "oracle.json", 4096)

    toy = folder / "toy"
    names = json.loads(checked(ROOT / "native.json", 16384))["toy"]
    assert {p.name for p in toy.iterdir()} == set(names)
    for k in names:
        if k.endswith("-invalid.err"):
            assert b"noncanonical lane" in checked(toy / k, 16384)
        elif k.endswith(".err"):
            assert checked(toy / k, 0) == b""
    expected["exe"] = worker
    assert json.loads(checked(toy / "passed.json", 4096)) == expected
    return worker
