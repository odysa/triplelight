"""Recheck all three interfaces from one clean revision, preserving the earlier releases."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path

from audit import audit_fixture
from comparison_report import correction, replay as check_previous, responses
from prepare import require
from trial import BINS
from windows import expected

PIN = "a56ed96bcbee7751242d2638470a38ac35c59ae5"
TRIALS = ("check_equality", "comparison", "windows", "correction")


def compare(journal, previous, meta, windows):
    """Compare complete typed responses, treating every missing result as a difference."""
    columns = "answer" if windows else "vector"
    changes, invalid = [], []
    old = previous["windows" if windows else "cmp"]["second"]
    second = responses(old, "second", windows, {"second": previous["equality"]["second"][0]["subjects"]})
    exact = responses(journal, "exact", windows, {"exact": meta})
    count = 0
    for before, after in zip(second, exact, strict=True):
        require(before[:3] == after[:3], "changed diagnostic order")
        mode, source, case, result = after
        count += 1
        if (before[-1]["status"] != "ok" or result["status"] != "ok"
                or before[-1][columns] != result[columns]):
            changes.append([mode, source, case])
        if windows and result.get("answer") != expected(case):
            invalid.append([mode, source, case])
    return dict(requests=count, changed_or_incomplete=changes, calendar_errors=invalid if windows else None)


def summary(root, archive):
    data = json.loads(gzip.decompress(archive))
    require(data.keys() == set(TRIALS), "wrong clean rebuild trials")
    primary = json.loads(gzip.decompress((root / "observations.json.gz").read_bytes()))["10000"]
    previous = json.loads(gzip.decompress((root / "comparison.json.gz").read_bytes()))
    meta = data["check_equality"][0]["subjects"]
    require(meta["revision"] == PIN and meta["files"].keys() == {"revision", *BINS.values()}
            and meta["files"]["revision"] == sha256((PIN + "\n").encode()).hexdigest(), "wrong clean rebuild")
    previous_hashes = previous["equality"]["second"][0]["subjects"]["files"]
    hashes = {k: previous_hashes[k] == meta["files"][k] for k in BINS.values()}
    return dict(sha256=sha256(archive).hexdigest(), revision=PIN, same_binary=hashes,
                equality=audit_fixture(data["check_equality"], "main", meta),
                operators=compare(data["comparison"], previous, meta, False),
                windows=compare(data["windows"], previous, meta, True),
                original=correction(data["correction"], primary, meta))


def replay(root, source=None):
    check_previous(root)
    path = root / "exact.json.gz"
    output = root / "exact.json"
    if source:
        raw = {key: list(map(json.loads, (source / (key + "-exact.jsonl")).read_bytes().splitlines()))
               for key in TRIALS}
        archive = gzip.compress(json.dumps(raw, separators=(",", ":"), sort_keys=True).encode(), mtime=0)
    else:
        archive = path.read_bytes()
    text = json.dumps(summary(root, archive), sort_keys=True, indent=2) + "\n"
    if source:
        require(not path.exists() and not output.exists(), "preserve previous clean rebuilds")
        path.write_bytes(archive)
        output.write_text(text)
    require(output.read_text() == text, "stale clean rebuild")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--seal", type=Path)
    args = parser.parse_args()
    replay(args.root, args.seal)
