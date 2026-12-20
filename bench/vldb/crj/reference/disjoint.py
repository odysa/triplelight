"""Independently check one empty result without evaluating its disconnected product."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from closure_check import HERE, WD, cases, digest, hdt, manifest, mapping

KEY = "multiple_bgps/171"
REQUEST = "d69ad5849adb7d09a87cd8065832faff236b7bb8b72f8f311ad24bcd2dcbcefc"
NAMES = [f"x{i}" for i in range(1, 8)]
JAVA = [WD / "jena/HdtVariant.java", HERE / "HdtDisjoint.java"]


def parse(lines):
    if len(lines) != 5:
        raise ValueError("incomplete HDT or ARQ proof")
    out = {}
    for line, role in zip(lines[:2], ("subject", "object"), strict=True):
        match = re.fullmatch(rf"role={role} rows=([0-9]+) shared_terms=([0-9]+)", line)
        if not match:
            raise ValueError("wrong HDT role or count")
        rows, common = map(int, match.groups())
        if not 0 <= common <= rows or rows == 0:
            raise ValueError("invalid section counts")
        out[role] = dict(rows=rows, shared_terms=common)
    if lines[2:] != ["joint_terms=0", "jena reversed=true empty", "jena reversed=false empty"]:
        raise ValueError("nonempty or unverified mandatory component")
    # For this fixed graph the object support alone gives the stronger
    # witness. It excludes equality with *any* subject in the dictionary.
    if out["object"]["shared_terms"] != 0:
        raise ValueError("object-only witness failed")
    return out


def capture(args):
    case = next(c for c in cases(args.source, "full") if c.key == KEY)
    if digest(case.query) != REQUEST or sorted(case.variables) != NAMES:
        raise ValueError("wrong SELECT * request")
    # The pinned request is one conjunction of six mandatory triple
    # patterns. Exactly these two share ?x3 in opposite roles.
    a, b = [re.findall(pattern, case.query.decode()) for pattern in
            (r"\?x3 <([^>]+)> \?x4 \.", r"\?x6 <([^>]+)> \?x3 \.")]
    if len(a) != 1 or len(b) != 1:
        raise ValueError("ambiguous witness")
    evidence = manifest([case], "disjoint-support-v1")
    evidence.update(hdt.identity(args))
    evidence["index_sha256"] = hdt.verify_index(args.index, evidence["hdt_sha256"])
    plan = mapping(WD / "variant.json", evidence)
    evidence["sources"] = {p.name: digest(p.read_bytes()) for p in JAVA}
    with tempfile.TemporaryDirectory(prefix="disjoint-") as scratch:
        cmd = hdt.java_command(args, scratch)
        subprocess.run(["javac", "-cp", cmd[-1], "-d", scratch, *JAVA], check=True)
        cmd[-1] = scratch + os.pathsep + cmd[-1]
        cmd.extend(["HdtDisjoint", args.store, a[0], b[0], "-", "-", args.index / "reverse.foq", *plan])
        wire = subprocess.check_output(cmd, text=True, timeout=240)
    evidence["observations"] = wire.splitlines()
    evidence["witness"] = parse(evidence["observations"])
    evidence["answers"] = {KEY: [0, digest(json.dumps(NAMES).encode())]}
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    hdt.add_arguments(parser)
    parser.add_argument("--index", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    hdt.validate(parser, args)
    if args.fixture_triples is not None:
        parser.error("expected the pinned graph")
    result = capture(args)
    with args.output.open("x") as output:
        print(json.dumps(result, indent=2), file=output)


if __name__ == "__main__":
    main()
