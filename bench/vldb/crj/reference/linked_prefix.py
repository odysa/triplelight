#!/usr/bin/env python3
"""Verify the bag before the final fixed filter of the frozen query 125."""
import argparse
from dataclasses import replace
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile

from closure_check import HERE, WD, cases, digest, hdt, manifest, mapping, read_bag


def prefix_125(case):
    # The only frozen query with a second (grounded) filter after the
    # measured closure. Remove exactly that filter, without DISTINCT.
    if case.key != "c2rpqs/125":
        raise ValueError("unexpected prefix input")
    query, count = re.subn(rb"\?x2 \(<[^<>]+>\)\+ <[^<>]+> \.\s*\}\Z", b"}", case.query)
    prefix = replace(case, query=query)
    if count != 1 or prefix.variables != case.variables:
        raise ValueError("unexpected trailing closure")
    return prefix


def compute(args):
    original = next(case for case in cases(args.source, "full") if case.key == "c2rpqs/125")
    selected = [prefix_125(original)]
    evidence = manifest(selected, "closure-prefix-125-v1")
    evidence["original_sha256"] = digest(original.query)
    checker = "HdtClosure"
    evidence.update(hdt.identity(args))
    evidence["index_sha256"] = hdt.verify_index(args.index, evidence["hdt_sha256"])
    plan = mapping(WD / "variant.json", evidence)
    source = [WD / "jena/HdtVariant.java", HERE / f"{checker}.java"]
    evidence["sources"] = {f.name: digest(f.read_bytes()) for f in source}
    evidence["java"] = subprocess.check_output([args.java, "-version"], text=True,
                                                stderr=subprocess.STDOUT).splitlines()[0]
    evidence["engine"] = "HDT link joins + complete one-direction BFS"
    evidence["answers"] = {}
    with tempfile.TemporaryDirectory(prefix="closure-reference-") as scratch, tempfile.TemporaryFile() as wire:
        command = hdt.java_command(args, scratch)
        subprocess.run(["javac", "-cp", command[-1], "-d", scratch, *source], check=True)
        command[-1] = scratch + os.pathsep + command[-1]
        command.extend([checker, args.store, str(args.expected_triples), "-", "-",
                        str(args.expected_subjects), args.index / "reverse.foq", *plan])
        payload = b"".join(case.query + b"\n" for case in selected)
        subprocess.run(command, input=payload, stdout=wire, check=True, timeout=args.timeout)
        wire.seek(0)
        for case in selected:
            evidence["answers"][case.key] = read_bag(wire, case.variables)
        if wire.read():
            raise ValueError("unexpected extra result")
    return evidence


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    hdt.add_arguments(parser)
    parser.add_argument("--index", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--timeout", type=int, default=900)
    parser.set_defaults(heap_mb=4096)
    args = parser.parse_args(argv)
    hdt.validate(parser, args)
    if args.fixture_triples is not None or args.timeout < 1 or not shutil.which("javac"):
        parser.error("use the pinned data and a JDK with a positive timeout")
    record = compute(args)
    with args.output.open("x") as f:
        print(json.dumps(record, indent=2), file=f)


if __name__ == "__main__":
    main()
