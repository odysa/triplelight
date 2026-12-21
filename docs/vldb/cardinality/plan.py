"""Build the count-only registration without reading an HDT file or reverse index."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

from .capture import MAIN, ORDER, OUT, canonical, load
from . import java
from audit_pack import SUPPORT, parse, require, same
from factor_scope import pinned
from prepare import REVISION, digest

FAMILIES = ("single_bgps", "multiple_bgps", "opts")
DIRECT = [key for key in ORDER if key.split("/")[0] in FAMILIES]
CAPTURE = "01387e6e291766435c55a4b78a4d58d63624141fd297b5d83dafa2afb1750a0b"
COUNTS = ("oversized_rows", "oversized_bytes", "unsupported_bnode")


def selected(source):
    cases = {c.key: c for c in pinned(source)}
    require(list(cases) == list(ORDER), "query order drift")
    return {key: cases[key] for key in DIRECT}


def payload(cases, keys):
    texts = [cases[key].query for key in keys]
    require(all(b"\n" not in s and b"\r" not in s for s in texts), "not a single-line SELECT")
    return b"".join(s + b"\n" for s in texts)


def cohort(shapes):
    packet = load(OUT / "observations.json.gz")
    require(digest(canonical(packet)) == CAPTURE, "different selection archive")
    profiles = packet["profiles"][packet["jobs"][MAIN]["profile"]]
    base = dict(zip(ORDER, profiles, strict=True))
    focus, extension, controls = [], [], []
    for family in FAMILIES:
        prefix = family + "/"
        family_cases = [key for key in DIRECT if key.startswith(prefix)]
        for key in family_cases:
            if base[key][0] in COUNTS:
                focus.append(key)
                if shapes[key][0] != "stars":
                    extension.append(key)
        # Distinct matched worker controls, ordered by historical case rank.
        for active, size in ((True, 2), (False, 4)):
            options = [key for key in family_cases if base[key][0] == "ok"
                       and (shapes[key][0] == "stars") == active]
            controls.extend(options[:size])
    require(Counter(key.split("/")[0] for key in focus) == dict(zip(FAMILIES, (74, 146, 164), strict=True)),
            "count-only cohort changed")
    require(len(extension) == 41 and len(controls) == 14, "different extension")
    lookup = set(controls + extension)
    require(len(lookup) == len(controls) + len(extension), "overlapping controls")
    return dict(focus=focus, extension=extension, controls=controls, joined=[k for k in DIRECT if k in lookup])


def register(source, tool, private):
    cases = selected(source)
    all_queries = payload(cases, DIRECT)
    runtime = java.compile_java(tool, private)
    raw = java.execute(private, "syntax", [*runtime, "HdtSizes"], all_queries)
    _, checks = java.unpack(raw, len(DIRECT), "syntax")
    shapes = {key: [r["status"], r["centers"], r["arms"]] for key, r in zip(DIRECT, checks, strict=True)}
    roster = cohort(shapes)
    graph, jars = java.dependencies()
    return dict(format="wd-size-plan-v1", source=REVISION, manifest=SUPPORT["full_manifest_sha256"],
                observation_sha256=CAPTURE, reference_recipe=java.PIN, graph=graph, jars_sha256=digest(canonical(jars)),
                sources=java.source_hashes(), jdk=subprocess.check_output(
                    ["java", "-version"], env=java.environment(), text=True, stderr=subprocess.STDOUT).splitlines()[0],
                limits=dict(heap_mib=768, active_processors=1, scan_seconds=600, join_seconds=20,
                              join_searches=20_000_000, join_visits=150_000_000, probe_seconds=1200),
                all_input_sha256=digest(all_queries), fallback_input_sha256=digest(payload(cases, roster["joined"])),
                syntax_sha256=digest(raw), shapes=shapes, **roster)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("tool", type=Path)
    parser.add_argument("private", type=Path)
    parser.add_argument("--match", type=Path)
    args = parser.parse_args()
    args.private.mkdir()
    plan = register(args.source, args.tool, args.private)
    if args.match:
        require(same(plan, parse(args.match.read_bytes())), "different preparation")
    print(json.dumps(plan, indent=2, sort_keys=True))
