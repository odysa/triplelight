"""Archive trust boundary and six-block arithmetic shared by the two replays."""

import gzip
import hashlib
import json
import math
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
PIN = "9feaceb5864878a4f194c0232521db1b910ed9033f5885f7085bdbe55cbd294f"


def check(condition, context):
    if not condition:
        raise ValueError(context)


def uint(value):
    return type(value) is int and 0 <= value < 2**64


def pinned(path, expected):
    check(path.is_file() and not path.is_symlink(), "untrusted file")
    raw = path.read_bytes()
    check(hashlib.sha256(raw).hexdigest() == expected, "digest mismatch for " + path.name)
    return raw


def document(raw):
    obj = json.loads(raw)
    normalized = json.dumps(obj, allow_nan=False, separators=(",", ":"), sort_keys=True) + "\n"
    check(normalized.encode("ascii") == raw, "duplicate keys or noncanonical JSON")
    return obj


def load(experiment, directory=ROOT / "data"):
    check(experiment in ("A119", "B126"), "experiment")
    check(
        not directory.is_symlink()
        and {f.name for f in directory.iterdir()} == {"index.json", "A119.json.gz", "B126.json.gz"},
        "archive roster",
    )
    index = document(pinned(directory / "index.json", PIN))
    name = experiment + ".json.gz"
    payload = pinned(directory / name, index["files"][name])
    return document(gzip.decompress(payload))


def close(actual, expected, key):
    check(math.isclose(float(actual), float(expected), rel_tol=2e-13, abs_tol=2e-12), key)


def paired(candidate, control):
    """Preserve orientation, signed deltas and all six block ratios. Lower is better."""
    check(len(candidate) == len(control) == 6, "six matched blocks")
    check(min(candidate + control) >= 0, "negative cost")
    diff = [x - y for x, y in zip(candidate, control, strict=True)]
    ratios = [None if y == 0 else x / y for x, y in zip(candidate, control, strict=True)]
    valid = None not in ratios
    return dict(
        wins=sum(v < 0 for v in diff),
        losses=sum(v > 0 for v in diff),
        ties=diff.count(0),
        candidate_sum=sum(candidate),
        control_sum=sum(control),
        delta=sum(diff),
        median_delta=median(diff),
        smallest_delta=min(diff),
        largest_delta=max(diff),
        total_ratio=sum(candidate) / sum(control) if valid else None,
        paired_median=median(ratios) if valid else None,
        ratios=ratios,
    )
