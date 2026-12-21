#!/usr/bin/env python3
"""Compare full IRI bags for a pinned fragment using a separate HDT evaluator."""
import argparse
from dataclasses import replace
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
WD = HERE.parents[1] / "wdbench"
sys.path.insert(0, str(WD))
import hdt
from prepare import cases, digest, manifest
from reference import mapping

# Ten locally observed dispatches. This is a supplemental correctness
# target. The separate 2,658-query coverage run retains its original caps.
NUMBERS = (126, 127, 123, 124, 143, 133, 129, 132, 234, 125)


def read_bag(stream, variables):
    names = sorted(variables)
    if stream.readline().split() != [b"H", *(v.encode() for v in names)]:
        raise ValueError("wrong projection")
    rows, terms = [], {}
    for raw in stream:
        if not raw.endswith(b"\n"):
            raise ValueError("incomplete result")
        kind, *values = raw.split()
        if kind == b"R" and not terms and len(values) == len(names):
            rows.append(values)
        elif kind == b"D" and len(values) == 2 and values[0] not in terms:
            key, iri = values
            cell = dict(type="uri", value=iri.decode())
            terms[key] = json.dumps(cell, sort_keys=True, separators=(",", ":")).encode()
        elif kind == b"E" and values == [str(len(rows)).encode()]:
            break
        else:
            raise ValueError("invalid result protocol")
    else:
        raise ValueError("incomplete result")
    if {k for row in rows for k in row} != terms.keys():
        raise ValueError("projection and dictionary disagree")
    result = hashlib.sha256(json.dumps(names).encode())
    for row in sorted(b"[" + b",".join(terms[key] for key in r) + b"]" for r in rows):
        result.update(b"\n" + row)
    return [len(rows), result.hexdigest()]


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
    pool = {case.key: case for case in cases(args.source, "full")}
    support = getattr(args, "support", False)
    numbers = (217,) if args.anchored else (6, 273, 152) if support else NUMBERS
    support |= args.anchored
    checker = "HdtSupport" if support else "HdtClosure"
    selected = [pool[f"c2rpqs/{i}"] for i in numbers]
    if getattr(args, "prefix_125", False):
        original = pool["c2rpqs/125"]
        selected = [prefix_125(original)]
        evidence = manifest(selected, "closure-prefix-125-v1")
        evidence["original_sha256"] = digest(original.query)
    else:
        evidence = manifest(selected, "closure-anchored-v1" if args.anchored else "closure-support-v1" if support else "closure-links-v1")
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
    extra = parser.add_mutually_exclusive_group()
    extra.add_argument("--anchored", action="store_true", help="check the two-anchor join using independent HDT probes")
    extra.add_argument("--support", action="store_true", help="interpret the three support queries by independent HDT probes")
    extra.add_argument("--prefix-125", action="store_true", help="omit the last fixed path of case 125")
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
