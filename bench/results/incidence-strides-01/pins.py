"""Bounded release files and fixed public dependencies."""

import hashlib
import json
import os
from pathlib import Path

if not __debug__:
    raise RuntimeError("disable -O")
ROOT = Path(__file__).resolve().parent
HISTORY = Path(os.environ.get("TRIPLELIGHT_RESULTS", ROOT.parent)).resolve()
E = ROOT / "evidence"
INPUTS = "84ee410c86daa1e5a993621138da2bc5d6dcdb99d7717429f0da47263d5f1d3b"
RESULT = "655b394bf71e013b6dbfcc4521c37e8549ecaf6f0b2708f37827a55861a56092"


def digest(b):
    return hashlib.sha256(b).hexdigest()


def small(p):
    assert p.is_file() and not p.is_symlink() and p.stat().st_size <= (2 << 20), p.name
    with p.open("rb") as f:
        raw = f.read((2 << 20) + 1)
    assert len(raw) <= 2 << 20
    return raw


def sha(p):
    return digest(small(p))


def encoded(o):
    return (json.dumps(o, allow_nan=False, sort_keys=True, indent=2) + "\n").encode()


def read(p):
    raw = small(p)
    doc = json.loads(raw)
    assert encoded(doc) == raw, p.name
    return doc


def manifest(p):
    result = {}
    for line in small(p).decode("ascii").splitlines():
        key, name = line.split("  ")
        assert name not in result and name == Path(name).as_posix()
        assert not name.startswith("/") and ".." not in Path(name).parts
        assert len(key) == 64 and key == bytes.fromhex(key).hex()
        result[name] = key
    return result


def verify(root, p):
    files = manifest(p)
    for name, expected in files.items():
        assert sha(root / name) == expected, name
    return files


def distribution():
    files = verify(ROOT, ROOT / "SHA256SUMS")
    assert {
        x.relative_to(ROOT).as_posix()
        for x in ROOT.rglob("*")
        if x.is_file() or x.is_symlink()
    } == set(files) | {"SHA256SUMS"}
    assert sum((ROOT / name).stat().st_size for name in files) < 1 << 20
    return sha(ROOT / "SHA256SUMS")


assert sha(ROOT / "INPUTS.sha256") == INPUTS and sha(E / "finished.json") == RESULT
verify(HISTORY, ROOT / "INPUTS.sha256")
source_root = HISTORY / "incidence-coarse-source-01"
verify(source_root, source_root / "SHA256SUMS")
