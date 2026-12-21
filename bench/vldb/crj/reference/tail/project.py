#!/usr/bin/env python3
"""Select the uncovered typed pairs and derive a predicate-complete HDT slice."""

import argparse
from pathlib import Path
import hashlib
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "wdbench"))
import hdt
from prepare import cases, manifest
from reference import mapping
from owned_protocol import anchor_inputs, reference
from audit_pack import require

HERE = Path(__file__).resolve().parent
WD = HERE.parents[2] / "wdbench"
TARGETS = ("c2rpqs/526", "c2rpqs/464")
CONTROLS = tuple(
    "c2rpqs/" + n
    for n in "429 403 388 365 418 130 70 63 62 5 440 189 90 67 188 234 34 406".split()
)
BASE = "http://www.wikidata.org/"
PREFIX = dict(P=BASE + "prop/direct/", Q=BASE + "entity/")


def schedule(all_cases, keys):
    catalog = {case.key: case for case in all_cases}
    known = reference("full") | anchor_inputs()[0]["answers"]
    require(
        len(keys) == len(set(keys)) == 138 and set(keys).isdisjoint(known),
        "supplement cohort",
    )
    require(set(CONTROLS) <= known.keys(), "control without existing answer")
    labels = list(keys) + list(CONTROLS) + list(TARGETS)
    require(len(set(labels)) == len(labels), "overlapping assignments")
    selected = [catalog[k] for k in labels]
    names = set()
    for case in selected:
        for iri in re.findall(r"<([^>]+)>", case.query.decode("ascii")):
            word = iri.rsplit("/", 1)[-1]
            require(
                bool(re.fullmatch("[PQ][0-9]+", word))
                and iri == PREFIX[word[0]] + word,
                "unsupported term",
            )
            names.add(word)
    return selected, sorted(names)


def stamp(path):
    return dict(bytes=path.stat().st_size, sha256=file_hash(path))


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, record):
    with path.open("x") as f:
        print(json.dumps(record, sort_keys=True, indent=2), file=f)


def compile_java(args, sources):
    build = args.output / "classes"
    build.mkdir()
    command = hdt.java_command(args, build)
    subprocess.run(["javac", "-cp", command[-1], "-d", build, *sources], check=True)
    command[-1] = str(build) + os.pathsep + command[-1]
    return command


def run(args):
    out = args.output
    keys = (HERE / "cohort.txt").read_text().splitlines()
    requests, names = schedule(cases(args.source, "full"), keys)
    info = manifest(requests, "tail-v1")
    info.update(held_controls=list(CONTROLS), extra_targets=list(TARGETS), keys=keys)
    out.mkdir()
    (out / "request.txt").write_text("".join(n + "\n" for n in names))
    print("hashed case assignment", len(keys), len(requests), len(names), flush=True)
    sources = [WD / "jena/HdtVariant.java", HERE / "Projection.java"]
    java = compile_java(args, sources)
    info["sources"] = {f.name: file_hash(f) for f in sources}
    info["java"] = subprocess.check_output(
        [args.java, "-version"], text=True, stderr=subprocess.STDOUT
    ).splitlines()[0]
    info.update(hdt.identity(args))
    info["index_sha256"] = hdt.verify_index(args.index, info["hdt_sha256"])
    plan = mapping(WD / "variant.json", info)
    write(out / "registration.json", info)
    for op in ("check", "project"):
        print("stage", op, flush=True)
        subprocess.run(
            [
                *java,
                "Projection",
                args.store,
                str(args.expected_triples),
                op,
                out,
                str(args.expected_subjects),
                args.index / "reverse.foq",
                *plan,
            ],
            check=True,
            timeout=args.timeout,
        )
    names = {word for word in names if word.startswith("P")} | {"any"}
    tables = {name + ".pairs" for name in names} | {
        "catalog.txt",
        "request.txt",
        "registration.json",
    }
    write(out / "projection.json", {name: stamp(out / name) for name in sorted(tables)})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    hdt.add_arguments(p)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--index", type=Path, required=True)
    p.add_argument("--timeout", type=int, default=3600)
    a = p.parse_args()
    hdt.validate(p, a)
    require(a.fixture_triples is None and a.timeout > 0, "expected pinned graph")
    run(a)
