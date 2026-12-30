#!/usr/bin/env python3
"""Verify a private WDBench checkout and freeze query identities without copying query text."""
import argparse
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re

REVISION = "6767ee2612ad0cde510c3e2791f4ad7acf7794ab"
# Relative to Queries/ at the revision above. Hash raw bytes including whitespace.
FILES = {
    "single_bgps": (280, "9cc37e9fab345adde151f04c3596c26cd716c049f1141cfb232f6cdfee53aa24"),
    "multiple_bgps": (681, "eda026a5b75018ce0c425d555bf357ddc3af361311ca7d84d9c8fb5ca583d348"),
    "opts": (498, "e6f8d1a24df1af3893f3f7ce4a372c494f5d101133ce5398b59fbd79988f5c7a"),
    "paths": (660, "d2a1aa87a2b256d22b71765648b7136eaa7942a8aa737e0b933e5106d2a81cec"),
    "c2rpqs": (539, "a3fa446a74c3c05a901708f41616d6d7861ddab7f082ce6107caeba372a7c233"),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Case:
    category: str
    number: int
    query: bytes = field(repr=False)

    @property
    def key(self):
        return f"{self.category}/{self.number}"

    @property
    def variables(self):
        # In these five hash-pinned files every variable is ?x followed by
        # digits. Some path expressions have no variables at all.
        return {v.decode("ascii") for v in re.findall(rb"\?(x[0-9]+)", self.query)}

    @property
    def rank(self):
        return digest(self.key.encode("ascii"))


def cases(root, suite):
    selected = []
    for category, (count, expected) in FILES.items():
        raw = (root / "Queries" / f"{category}.txt").read_bytes()
        if digest(raw) != expected:
            raise ValueError(f"wrong source bytes for {category}")
        group = []
        for number, line in enumerate(raw.splitlines(), 1):
            prefix, _, pattern = line.partition(b",")
            if prefix != str(number).encode() or not pattern.strip():
                raise ValueError(f"invalid pattern record in {category} at line {number}")
            group.append(Case(category, number, b"SELECT * WHERE { " + pattern + b" }"))
        if len(group) != count:
            raise ValueError(f"wrong source count for {category}")
        group.sort(key=lambda c: c.rank)
        selected.extend(group[:6] if suite == "gate" else group)
    return sorted(selected, key=lambda c: c.rank)


def manifest(selected, suite):
    return {
        "source_commit": REVISION,
        "source_sha256": {k: sha for k, (_, sha) in FILES.items()},
        "suite": suite,
        "query_sha256": {case.key: digest(case.query) for case in selected},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="checkout containing Queries/")
    parser.add_argument("output", type=Path, help="new shareable manifest file")
    parser.add_argument("--suite", choices=["gate", "full"], default="gate")
    parser.add_argument("--private-rq", type=Path, help="optionally write private SELECTs for independent verification")
    args = parser.parse_args()
    selected = cases(args.source, args.suite)
    with args.output.open("x") as out:
        json.dump(manifest(selected, args.suite), out, indent=2)
        out.write("\n")
    if args.private_rq:
        args.private_rq.mkdir()
        for case in selected:
            (args.private_rq / (case.key.replace("/", "-") + ".rq")).write_bytes(case.query)
    print(f"Verified {len(selected)} query identities")


if __name__ == "__main__":
    main()
