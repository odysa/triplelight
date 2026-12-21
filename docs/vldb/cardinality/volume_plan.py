"""Freeze all WDBench path syntax and cohorts using prior status only, without an HDT."""
import argparse
from collections import defaultdict, deque
import json
from pathlib import Path

from . import acquire, java, plan, report, volume_io
from .capture import ID_COUNTS, MAIN, ORDER, OUT, canonical, load
from audit_pack import parse, require, same
from factor_scope import pinned
from prepare import digest

FAMILIES = ("paths", "c2rpqs")
PATHS = [k for k in ORDER if k.split("/")[0] in FAMILIES]


def selected(source):
    cases = {c.key: c for c in pinned(source)}
    require(list(cases) == list(ORDER) and len(PATHS) == 1199, "different corpus identity")
    return {k: cases[k] for k in PATHS}


def prior():
    data = load(OUT / "observations.json.gz")
    require(digest(canonical(data)) == plan.CAPTURE, "different cohort archive")
    raw = data["profiles"][data["jobs"][MAIN]["profile"]]
    return data, dict(zip(ORDER, raw, strict=True))


def controls(base, syntax, anchors, prefix):
    """Round robin through shape buckets, preserving first occurrence order."""
    buckets = defaultdict(deque)
    for k in PATHS:
        if not k.startswith(prefix + "/") or base[k][0] != "ok":
            continue
        if k not in anchors or anchors[k][0] != "jena":
            continue
        status, branches, _, closures, seeds, modes = syntax[k]
        if status == "ready":
            buckets[modes, closures > 0, branches > 1, seeds > branches, base[k][1] == 0].append(k)
    queue = deque(buckets.values())
    result = []
    while queue and len(result) < 12:
        bucket = queue.popleft()
        result.append(bucket.popleft())
        if bucket:
            queue.append(bucket)
    require(len(result) == 12, "missing historical controls")
    return result


def cohort(syntax):
    _, base = prior()
    anchors, _, _, identity = report.anchors()
    verified = [k for family in FAMILIES for k in controls(base, syntax, anchors, family)]
    focus = [k for k in PATHS if base[k][0] in ID_COUNTS]
    secondary = [k for k in PATHS if base[k][0] != "ok" and base[k][0] not in ID_COUNTS]
    jobs = verified + focus + secondary
    require([sum(k.startswith(f + "/") for k in focus) for f in FAMILIES] == [196, 110]
            and [sum(k.startswith(f + "/") for k in secondary) for f in FAMILIES] == [56, 95],
            "historical status drift")
    require(len(set(jobs)) == len(jobs) and len(verified + focus) == volume_io.PHASES["primary"]
            and len(secondary) == volume_io.PHASES["secondary"], "overlapping stages")
    return dict(controls=verified, focus=focus, secondary=secondary, roster=jobs,
                reference_identity=identity, observation_sha256=plan.CAPTURE)


def register(source, tool, directory):
    direct = acquire.registration()
    require(volume_io.version() == direct["jdk"], "different Java runtime")
    data = selected(source)
    runtime = volume_io.compile_volume(tool, directory)
    raw = plan.payload(data, PATHS)
    result = java.execute(directory, "syntax", [*runtime, "HdtVolume"], raw)
    syntax = volume_io.shapes(result, PATHS)
    roster = cohort(syntax)
    return dict(format="wd-path-volume-plan-v1", dependency=acquire.PIN, manifest=direct["manifest"],
                jdk=direct["jdk"], java_sha256=volume_io.commitments(), syntax=syntax,
                syntax_sha256=digest(result), all_input_sha256=digest(raw), limits=volume_io.LIMITS,
                selected_input_sha256=digest(plan.payload(data, roster["roster"])), **roster)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("tool", type=Path)
    parser.add_argument("private", type=Path)
    parser.add_argument("--match", type=Path)
    args = parser.parse_args()
    args.private.mkdir()
    record = register(args.source, args.tool, args.private)
    if args.match:
        require(same(record, parse(args.match.read_bytes())), "registration drift")
    print(json.dumps(record, sort_keys=True, indent=2))
