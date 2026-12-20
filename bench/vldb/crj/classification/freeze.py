#!/usr/bin/env python3
"""Freeze the CRJ cohort from algebra only. No query text or IDs enter the output except case labels."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "wdbench"))
from prepare import cases, digest, manifest

FULL = "29e281fee6dd4002e6dfa561afade14c37754ac20996f8edaf96fceb633ef44e"
SIMPLE = {"plus", "star", "inverse_plus", "inverse_star"}
OPERATORS = SIMPLE | {"optional", "sequence", "alternative", "composite", "other"}
SHAPES = ("fixed", "same", "source", "target", "neither")


def parse(line):
    n, *sites = line.split()
    if not n.isdecimal() or not n.isascii():
        raise ValueError("invalid BGP count")
    for site in sites:
        op, shape = site.split("/")
        if op not in OPERATORS or shape not in (*SHAPES, "both"):
            raise ValueError("unrecognized site")
    return {"triples": int(n), "sites": sites}


def cohort(records):
    selected = {}
    for case, record in records.items():
        both = {s.split("/")[0] for s in record["sites"] if s.endswith("/both")}
        if both:
            selected[case] = "candidate" if both & SIMPLE else "unsupported_pair"
    selected["c2rpqs/222"] = "fixed_alternative"
    for shape in (*SHAPES, "no_path"):
        for case, record in records.items():
            if case in selected or case.split("/")[0] not in ("paths", "c2rpqs"):
                continue
            sites = record["sites"]
            if (shape == "no_path" and not sites) or (
                len(sites) == 1 and sites[0] in {f"{op}/{shape}" for op in SIMPLE}
            ):
                selected[case] = shape
                break
        else:
            raise ValueError(f"missing {shape} control")
    return {key: selected[key] for key in records if key in selected}


def freeze(source, parser):
    frozen = cases(source, "full")
    revision = digest((json.dumps(manifest(frozen, "full"), indent=2) + "\n").encode())
    if revision != FULL or len(frozen) != 2658:
        raise ValueError("wrong WDBench order or source identity")
    requests = b"".join(case.query + b"\n" for case in frozen)
    worker = subprocess.run([parser], input=requests, capture_output=True)
    if worker.returncode:
        raise ValueError(f"parser failed after {len(worker.stdout.splitlines())} records")
    records = {q.key: parse(line) for q, line in zip(frozen, worker.stdout.decode().splitlines(), strict=True)}
    selected = cohort(records)
    if list(selected) != json.loads(Path(__file__).with_name("cohort.json").read_bytes()):
        raise ValueError("changed frozen cohort")
    return dict(format="crj-static-v1", manifest_sha256=revision, selection=selected, records=records)


def emit(out, data):
    with out.open("x") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--parser", type=Path, required=True)
    args = parser.parse_args()
    result = freeze(args.source, args.parser.resolve())
    args.output.mkdir()
    emit(args.output / "static.json", result)
    emit(args.output / "cohort.json", list(result["selection"]))
    print(len(result["records"]), dict(Counter(result["selection"].values())))


if __name__ == "__main__":
    main()
