"""Freeze residual assignments, implementation and parser without opening the benchmark graph."""
import argparse
import json
from pathlib import Path
import subprocess

from . import acquire, java, separator
from .capture import canonical
from audit_pack import SUPPORT, parse, require, same
from prepare import digest


def build(source, tool, directory):
    base = acquire.registration()
    cases = acquire.plan.selected(source)
    command = separator.compile_worker(tool, directory)
    payload, prepared = separator.prepared(cases, directory, command)
    version = subprocess.check_output(["java", "-version"], env=java.environment(),
                                      text=True, stderr=subprocess.STDOUT).splitlines()[0]
    require(version == base["jdk"], "different Java runtime")
    graph, libraries = java.dependencies()
    summary = dict(format="wd-separator-plan-v1", prior_plan=acquire.PIN,
                   source=base["source"], manifest=SUPPORT["full_manifest_sha256"],
                   graph=graph, jdk=version, jars_sha256=digest(canonical(libraries)),
                   input_sha256=digest(payload), sources=separator.sources(),
                   arms=list(separator.ARMS), first_by_rank_modulo_two=list(separator.ARMS),
                   limits=separator.LIMITS, **prepared)
    return command, payload, summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for label in ("source", "tool", "private"):
        parser.add_argument(label, type=Path)
    parser.add_argument("--match", type=Path)
    args = parser.parse_args()
    args.private.mkdir()
    _, _, commitment = build(args.source, args.tool, args.private)
    if args.match:
        require(same(commitment, parse(args.match.read_bytes())), "changed assignment or implementation")
    print(json.dumps(commitment, indent=2, sort_keys=True))
