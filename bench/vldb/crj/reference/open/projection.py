#!/usr/bin/env python3
"""Count the projected step relation independently on the immutable HDT source."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from open_check import IDS, cases, digest
from dispatch import checksum

SOURCE = Path(__file__).with_name("HdtProjection.java")


def compute(args):
    reference = json.loads(args.reference.read_bytes())
    if checksum(args.hdt) != reference["hdt_sha256"]:
        raise ValueError("wrong HDT source")
    jars = {"lib/" + p.name: checksum(p) for p in args.lib.glob("*.jar")}
    if jars != {k: v for k, v in reference["artifacts_sha256"].items() if k.startswith("lib/")}:
        raise ValueError("wrong HDT dependencies")
    pool = {case.key: case for case in cases(args.source, "full")}
    payload = []
    for key in IDS:
        case = pool[key]
        if digest(case.query) != reference["query_sha256"][key]:
            raise ValueError("wrong WDBench request")
        step = re.search(rb"\(<([^>]+)>\)\*/<", case.query)
        if not step:
            raise ValueError("expected a single forward step")
        payload.extend([step[1].decode(), str(reference["answers"][key]["step"])])
    with tempfile.TemporaryDirectory(prefix="projection-") as scratch:
        lib = str(args.lib / "*")
        subprocess.run(["javac", "-cp", lib, "-d", scratch, SOURCE], check=True)
        command = ["java", "-Xmx768m", "-XX:ActiveProcessorCount=2", "-cp", scratch + os.pathsep + lib,
                   "HdtProjection", args.hdt, str(reference["expected_triples"]), *payload]
        output = subprocess.check_output(command, timeout=900).splitlines()
    answers = {}
    for key, line in zip(IDS, output, strict=True):
        shared, keys, edges = map(int, line.split())
        original = reference["answers"][key]
        if shared != original["step_shared_objects"] or not 0 <= keys <= edges <= original["step"]:
            raise ValueError("invalid step support")
        answers[key] = dict(keys=keys, edges=edges)
    return dict(heap_mib=768, source_sha256=checksum(SOURCE), driver_sha256=checksum(Path(__file__)),
                reference_sha256=checksum(args.reference), hdt_sha256=reference["hdt_sha256"],
                query_sha256=reference["query_sha256"], answers=answers)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("hdt", "source", "lib", "reference", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    result = compute(args)
    with args.output.open("x") as out:
        print(json.dumps(result, indent=2), file=out)
