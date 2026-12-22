"""Freeze four independent count formulas using only syntax, prior ledger pins and tiny inputs."""
import argparse
import json
from pathlib import Path
import subprocess

from . import acquire, java, plan, residual_factors
from .capture import canonical
from audit_pack import parse, require, same
from factor_scope import parse as direct
from prepare import digest

ROOT = java.SOURCES.parent / "pairs"
EVIDENCE = java.RESULTS / "wd-cardinality-pairs"
CASES = {
    "multiple_bgps/139": "sAB tDt tCu sEF sGH",
    "multiple_bgps/604": "sAB tAB sPx tPx sQy tQy",
    "multiple_bgps/25": "sAB tAB uCt",
    "multiple_bgps/460": "sAB uCt sEF tGH",
}
LIMITS = dict(active_processors=1, heap_mib=768, array_mib=512, power=25, width=1 << 20,
              work=1 << 28, probes=1 << 31, seconds=2100)
PRIOR = "2eb9226453493cad1f00df23d3c5ba27b3b7e4da2a069550426ebe4908ddd9e5"


def domain():
    raw = (java.EVIDENCE / "scan.out").read_bytes()
    require(digest(raw) == PRIOR, "changed SPO census")
    dimensions = java.unpack(raw, len(plan.DIRECT), "scan")[0]
    return {k: dimensions[k] for k in ("triples", "subjects", "predicates", "objects", "shared")}


def sources():
    return {f.name: digest(f.read_bytes()) for f in sorted(ROOT.glob("*.java"))}


def compile_pairs(tool, directory):
    runtime = java.compile_java(tool, directory)
    java.execute(directory, "pairs", ["javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC",
                                     "--release", "17", "-cp", runtime[-1], "-d", directory / "classes",
                                     *sorted(ROOT.glob("*.java"))])
    return runtime


def forms(query, text):
    left, optional = direct(query)
    require(not optional, "unexpected optional")
    actual = residual_factors.shape([[v.decode() for v in row] for row in left], [])

    def role(label):
        return "?" + label if label.islower() else label

    expected = residual_factors.shape([[role(v) for v in row] for row in text.split()], [])
    require(actual == expected, "changed directions or identities")
    return dict(query_sha256=digest(query), shape_sha256=digest(canonical(actual)))


def setup(source, tool, directory):
    prior = acquire.registration()
    jdk = subprocess.check_output(["java", "-version"], env=java.environment(),
                                  text=True, stderr=subprocess.STDOUT).splitlines()[0]
    require(jdk == prior["jdk"], "different JDK")
    selected = plan.selected(source)
    payload = plan.payload(selected, CASES)
    keys = list(CASES)
    signatures = {k: forms(selected[k].query, shape) for k, shape in CASES.items()}
    expected = parse((java.EVIDENCE / "factors.json").read_bytes())["source"]["square"]
    require(same(signatures[keys[1]], expected), "unrelated shared-feature query")
    runtime = compile_pairs(tool, directory)
    command = [*runtime, "HdtPairCounts"]
    syntax = java.execute(directory, "syntax", command, payload)
    require(syntax == b"E 4\n", "Java syntax disagreement")
    stress = java.execute(directory, "table", [*runtime, "PairTableCheck"])
    result = dict(format="wd-squared-frequency-v1", direct_registration=acquire.PIN, jdk=jdk,
                  graph=prior["graph"], domain=domain(), scan_sha256=PRIOR, sources=sources(),
                  primary=keys[:2], later=keys[2:], signatures=signatures, limits=LIMITS,
                  input_sha256=digest(payload), table=stress.decode().splitlines())
    return command, payload, result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "tool", "directory"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--match", type=Path)
    args = parser.parse_args()
    args.directory.mkdir()
    record = setup(args.source, args.tool, args.directory)[2]
    if args.match:
        require(same(record, parse(args.match.read_bytes())), "changed pair plan")
    print(json.dumps(record, indent=2, sort_keys=True))
