"""Small canonical files. Public tables contain only explicit typed fields."""
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
SOURCES = ROOT.parent/"incidence-joint-controls-source-01"
SOURCE_PIN = "b31efd803105a3942b02ff0cd37bfdd5c8151e33e67fa87cee97ffa9772c9a7d"
CENSUS = ("cases.tsv", "centers.tsv", "count_candidates.tsv", "new_workloads.tsv", "summary.json")
FAILURE = "TypeError: dict() got multiple values for keyword argument 'files'"


def require(test, reason):
    if not test:
        raise ValueError(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def pin(value):
    require(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value), "digest")
    return value


def integer(value, maximum=(1 << 64)-1):
    require(isinstance(value, str) and re.fullmatch("0|[1-9][0-9]{0,19}", value)
            and int(value) <= maximum, "canonical number")
    return int(value)


def canonical(x):
    return (json.dumps(x, sort_keys=True, indent=2, allow_nan=False)+"\n").encode()


def read(file, mark=None, cap=4 << 20):
    require(file.is_file() and not file.is_symlink() and file.stat().st_size <= cap, "input envelope")
    data = file.read_bytes()
    require(len(data) <= cap and (not mark or digest(data) == pin(mark)), "input commitment")
    return data


def manifest(files):
    return "".join(f"{digest(files[k])}  {k}\n" for k in sorted(files)).encode("ascii")


def table(columns, rows):
    lines = ["\t".join(columns)]
    for row in rows:
        fields = [str(x) if x is not None else "-" for x in row]
        require(len(fields) == len(columns) and all(x and not any(c.isspace() for c in x) for x in fields),
                "table cells")
        lines.append("\t".join(fields))
    return ("\n".join(lines)+"\n").encode("ascii")


def scan(raw, columns):
    require(raw.endswith(b"\n") and b"\r" not in raw, "TSV line endings")
    rows = raw.decode("ascii").split("\n")
    require(rows[0] == "\t".join(columns), "TSV columns")
    for line in rows[1:-1]:
        parts = line.split("\t")
        require(len(parts) == len(columns), "TSV width")
        yield dict(zip(columns, parts, strict=True))
