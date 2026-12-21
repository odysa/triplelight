#!/usr/bin/env python3
"""Check the original target study and its paired logical-order replication."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path

from check_comparison import require
from check_donor import CACHE
import check_target
import target_trial

SEALS = {
    "scatter": "0cb307c54896a7bac2bf048a44ecd401f0a557b7887a11abd3ba3fddda7c4fb3",
    "ordered": "cd63a5958f6ff85184933c4ee93259f86691c4ba1a01ff0e1252544727c7299e",
}
FAILURE = "72bb9c818318b8afd4917d94d29b3ca2826f81105729d588ee8b3e7dfe15f12d"


def pair(raw):
    return (r for r in map(json.loads, raw.splitlines()) if r.get("mode") == "diagnostic")


def placement(left, right):
    """All signed call changes, preserving every other raw diagnostic field."""
    groups = {}
    for x, y in zip(pair(left), pair(right), strict=True):
        a, b = x.pop("cache"), y.pop("cache")
        require(x == y, "query shape or exact event trace changed")
        counts = None
        for l, r in zip(a, b, strict=True):
            if l.startswith("block_cache pos "):
                lhs, rhs = CACHE.fullmatch(l), CACHE.fullmatch(r)
                require(lhs and rhs and lhs.groups()[:3] == rhs.groups()[:3] and
                        lhs.groups()[4:] == rhs.groups()[4:], "different POS bytes or cache activity")
                counts = (int(lhs[4]), int(rhs[4]))
            else:
                require(l == r, "other pread or cache activity changed")
        require(counts is not None, "no POS trace")
        delta = counts[1] - counts[0]
        key = "/".join(str(x[k]) for k in ("store", "group", "arm", "cycle", "query"))
        require(key not in groups, "duplicate pair")
        groups[key] = dict(scatter=counts[0], ordered=counts[1], delta=delta)
    return groups


def summary(pairs, store):
    counts = Counter()
    for key, value in pairs.items():
        if key.startswith(store + "/"):
            delta = value["delta"]
            counts["more" if delta > 0 else "same" if delta == 0 else "fewer"] += 1
            counts["delta"] += delta
    return counts


def verify(directory, details=None):
    failure = (directory / "initial-failure.txt").read_bytes()
    require(sha256(failure).hexdigest() == FAILURE, "changed admission failure")
    if details:
        details.mkdir()
    fixture = target_trial.fixture()
    cohort = []
    output, raw = {}, {}
    for name, seal in SEALS.items():
        body = gzip.decompress((directory / (name + ".jsonl.gz")).read_bytes())
        require(sha256(body).hexdigest() == seal, "changed capture")
        setup = json.loads(body.split(b"\n", 1)[0])
        require(setup["system"] == "Darwin", "different platform")
        cohort.append({k: v for k, v in setup.items() if k not in ("files", "timestamp")})
        checked = check_target.verify(body, details / name if details else None, fixture=fixture)
        require(checked["placement"] == name, "wrong placement control")
        output[name] = checked
        raw[name] = body
    require(cohort[0] == cohort[1], "boot, executable, query set or controls changed")
    contrasts = placement(raw["scatter"], raw["ordered"])
    if details:
        (details / "placement.json").write_text(json.dumps(contrasts, indent=2, sort_keys=True) + "\n")
    return dict(studies=output, matched=len(contrasts),
                calls={k: summary(contrasts, k) for k in target_trial.STORES[1:]})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--details", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.archive, args.details), indent=2, sort_keys=True))
