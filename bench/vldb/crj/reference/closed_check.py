#!/usr/bin/env python3
"""Calculate a closed-walk bag from the separate pinned HDT file."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from closure_check import HERE, WD, hdt, cases, manifest, digest, mapping, read_bag


def compute(args):
    case = next(c for c in cases(args.source, "full") if c.key == "paths/201")
    evidence = manifest([case], "closed-links-v1")
    evidence.update(hdt.identity(args))
    evidence["index_sha256"] = hdt.verify_index(args.index, evidence["hdt_sha256"])
    plan = mapping(WD / "variant.json", evidence)
    source = [WD / "jena/HdtVariant.java", HERE / "HdtClosed.java"]
    evidence["sources"] = {f.name: digest(f.read_bytes()) for f in source}
    evidence["java"] = subprocess.check_output([args.java, "-version"], text=True,
                                                stderr=subprocess.STDOUT).splitlines()[0]
    evidence["engine"] = "HDT two-pass domain reduction, two-link prefixes and full reverse BFS"
    with tempfile.TemporaryDirectory(prefix="return-reference-") as scratch, tempfile.TemporaryFile() as wire:
        command = hdt.java_command(args, scratch)
        subprocess.run(["javac", "-cp", command[-1], "-d", scratch, *source], check=True)
        command[-1] = scratch + os.pathsep + command[-1]
        command.extend(["HdtClosed", args.store, str(args.expected_triples), "-", "-",
                        str(args.expected_subjects), args.index / "reverse.foq", *plan])
        subprocess.run(command, input=case.query + b"\n", stdout=wire, check=True, timeout=args.timeout)
        wire.seek(0)
        evidence["answers"] = {case.key: read_bag(wire, case.variables)}
        if wire.read():
            raise ValueError("unexpected extra result")
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    hdt.add_arguments(parser)
    parser.add_argument("--index", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    hdt.validate(parser, args)
    if args.fixture_triples is not None or args.timeout < 1 or not shutil.which("javac"):
        parser.error("use the pinned data and a JDK with a positive timeout")
    report = compute(args)
    with args.output.open("x") as f:
        print(json.dumps(report, indent=2), file=f)
