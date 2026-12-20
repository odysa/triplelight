#!/usr/bin/env python3
"""Pin and independently count two oversized result bags without exporting bindings."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from closure_check import HERE, WD, hdt, cases, manifest, digest, mapping


def compute(args):
    suite = {c.key: c for c in cases(args.source, "full")}
    loop, fan = suite["paths/152"], suite["c2rpqs/304"]
    evidence = manifest([loop, fan], "oversize-cardinalities-v1")
    evidence.update(hdt.identity(args))
    evidence["index_sha256"] = hdt.verify_index(args.index, evidence["hdt_sha256"])
    plan = mapping(WD / "variant.json", evidence)
    sources = [WD / "jena/HdtVariant.java", HERE / "HdtPathCounts.java"]
    evidence["sources"] = {f.name: digest(f.read_bytes()) for f in sources}
    evidence["java"] = subprocess.check_output([args.java, "-version"], text=True,
                                                stderr=subprocess.STDOUT).splitlines()[0]
    evidence["engine"] = "HDT SPO scan, closure intersections and separate witness multiplicities"
    with tempfile.TemporaryDirectory(prefix="path-counts-") as scratch:
        command = hdt.java_command(args, scratch)
        subprocess.run(["javac", "-cp", command[-1], "-d", scratch, *sources], check=True)
        command[-1] = scratch + os.pathsep + command[-1]
        queries = loop.query + b"\n" + fan.query + b"\n"
        # The aliases are injective and leave all numeric edges untouched.
        # Use a fresh heap for the SPO scan, without reverse index buffers.
        # Keep a diagnostic stack if either stage exhausts its heap.
        command.remove("-XX:+ExitOnOutOfMemoryError")
        for stage in ("mapping", "numeric"):
            job = [*command, "HdtPathCounts", args.store, str(args.expected_triples), stage, "-",
                   str(args.expected_subjects), args.index / "reverse.foq", *plan]
            result = subprocess.run(job, input=queries, timeout=args.timeout, stdout=subprocess.PIPE)
            if result.returncode:
                raise ValueError(f"{stage} exited {result.returncode}, {result.stdout[:256]!r}")
        data = json.loads(result.stdout)
    if (any(type(v) is not int or v < 0 for v in data.values())
            or data["subjects"] != args.expected_subjects
            or data["domain"] != data["subjects"] + data["objects"] - data["shared"]
            or not 0 < data["joint_subjects"] <= data["direct_bound"] <= data["fan_total"]):
        raise ValueError("invalid cardinality evidence")
    evidence["counts"] = data
    evidence["rows"] = {loop.key: data["domain"] + data["nonidentity"], fan.key: data["fan_total"]}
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
