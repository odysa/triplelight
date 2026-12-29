"""Small-table handling and input schema for the two-predicate study."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
LABELS = ("initial", "revised")
CASES = ("155", "158")
BASES = ("A", "B")
RANK = ("pages", "pages-rank", "pages-coalesced", "pages-adaptive")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def load_file(path):
    require(
        not path.is_symlink() and 0 < path.stat().st_size < (2 << 20),
        f"Bad input size or link at {path.name}",
    )
    return path.read_bytes()


def identity(path):
    data = load_file(path)
    return {"bytes": len(data), "sha256": sha256(data).hexdigest()}


def json_read(path):
    return json.loads(load_file(path))


def json_write(path, data):
    with path.open("x", encoding="ascii") as f:
        json.dump(data, f, sort_keys=True, indent=2, allow_nan=False)
        f.write("\n")


def read_csv(path):
    load_file(path)
    with path.open(encoding="ascii", newline="") as f:
        r = csv.DictReader(f)
        require(len(set(r.fieldnames)) == len(r.fieldnames), "Duplicate heading")
        rows = list(r)
    require(
        rows and all(None not in row and None not in row.values() for row in rows),
        "Empty or ragged table",
    )
    return rows


def write_csv(path, rows):
    rows = list(rows)
    require(len(rows) > 0, "No evidence")
    with path.open("x", encoding="ascii", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def pick(source, names):
    return {k: source[k] for k in names.split()}


def digest(code):
    require(isinstance(code, str) and re.fullmatch("[0-9a-f]{64}", code), "Expected SHA-256")
    return code


def file_id(file):
    n = file["bytes"]
    require(type(n) is int and n >= 0, "Invalid file length")
    return {"bytes": n, "sha256": digest(file["sha256"])}


def stats(treatment, reference, *, higher=False):
    require(treatment and len(treatment) == len(reference), "Mismatched observations")
    pairs = list(zip(treatment, reference, strict=True))
    quotients = [x / y for x, y in pairs if y > 0]
    ok = len(quotients) == len(pairs)
    return dict(
        n=len(pairs),
        treatment_median=median(treatment),
        reference_median=median(reference),
        median_delta=median(x - y for x, y in pairs),
        wins=sum((x > y if higher else x < y) for x, y in pairs),
        ties=sum(x == y for x, y in pairs),
        valid_ratios=len(quotients),
        median_ratio=median(quotients) if ok else None,
        lo_ratio=min(quotients) if ok else None,
        hi_ratio=max(quotients) if ok else None,
    )
