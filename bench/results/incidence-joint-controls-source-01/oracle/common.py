"""Canonical, bounded I/O for the synthetic controls and frozen syntax census."""
from hashlib import sha256
import json
from pathlib import Path
import re

HOME = Path(__file__).resolve().parent
SCORE = "n nnz q11 q21 q12 q22 wedge balanced upper hubs maxprod".split()
IRI = r"(?:https?://[A-Za-z0-9.-]+(?:/[A-Za-z0-9._~:/#-]*)?|urn:[A-Za-z0-9][A-Za-z0-9:._~-]*)"
PRED = re.compile(IRI)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def predicate(value):
    require(type(value) is str and len(value) <= 1024 and PRED.fullmatch(value), "unsupported IRI")
    return "<"+value+">"


def digest(data):
    return sha256(data).hexdigest()


def canonical(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, allow_nan=False)+"\n").encode()


def lines(columns, records):
    rows = ["\t".join(columns)]
    for record in records:
        values = [str(x) if x is not None else "-" for x in record]
        require(len(values) == len(columns) and all(x and not re.search(r"[\r\n\t]", x) for x in values),
                "invalid TSV row")
        rows.append("\t".join(values))
    return ("\n".join(rows)+"\n").encode()


def read(file, expected=None, cap=4 << 20):
    require(file.is_file() and not file.is_symlink() and file.stat().st_size <= cap, "file or size")
    data = file.read_bytes()
    require(len(data) <= cap and (expected is None or digest(data) == expected), "input changed")
    return data


def manifest(files):
    return "".join(f"{digest(files[k])}  {k}\n" for k in sorted(files)).encode("ascii")


def write_fresh(folder, files):
    require(folder.parent.is_dir() and not folder.is_symlink() and not folder.exists()
            and not folder.resolve().is_relative_to(HOME), "fresh directory outside kit required")
    folder.mkdir(mode=0o700)
    for name, raw in files.items():
        require(re.fullmatch("[a-zA-Z0-9_.-]+", name) and name not in (".", ".."), "unexpected output")
        with (folder/name).open("xb") as out:
            out.write(raw)
    with (folder/"SHA256SUMS").open("xb") as out:
        out.write(manifest(files))
    return digest(manifest(files))
