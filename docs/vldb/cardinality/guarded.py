"""A separate, conditional one-query census for a missing guarded product reference."""
import argparse
import json
from pathlib import Path
import subprocess

from . import java, pair_plan, pair_trial, plan, separator, separator_comparison, separator_trial
from audit_pack import require, same
from prepare import digest

HERE = java.SOURCES.parent / "guarded" / "GuardedCount.java"
EVIDENCE = java.RESULTS / "wd-cardinality-guarded"
LABEL = "multiple_bgps/285"
SHAPE = "sPx uQy APx"
LIMITS = dict(heap_mib=768, active_processors=1, array_mib=256, seconds=300)


def compile_guard(tool, directory):
    runtime = pair_plan.compile_pairs(tool, directory)
    java.execute(directory, "guard", ["javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC",
                                      "--release", "17", "-cp", runtime[-1], "-d", directory / "classes", HERE])
    return runtime


def prepare(source, tool, directory):
    anchors = pair_trial.registration()
    registered = separator_trial.registration()
    require(LABEL in registered["focus"] and registered["shapes"][LABEL] == ["parsed", 3, 0, 0],
            "uncalibrated source")
    jdk = subprocess.check_output(["java", "-version"], env=java.environment(),
                                  text=True, stderr=subprocess.STDOUT).splitlines()[0]
    require(jdk == anchors["jdk"], "different JDK")
    selected = plan.selected(source)
    payload = plan.payload(selected, [LABEL])
    shape = pair_plan.forms(selected[LABEL].query, SHAPE)
    runtime = compile_guard(tool, directory)
    command = [*runtime, "GuardedCount"]
    syntax = java.execute(directory, "syntax", command, payload)
    require(syntax == b"E 1\n", "check rejected")
    registration = dict(format="wd-guarded-bag-v1", source=LABEL, pattern=SHAPE, checks=shape,
                        domain=anchors["domain"], graph=anchors["graph"], jdk=jdk, limits=LIMITS,
                        implementation=digest(HERE.read_bytes()), input_sha256=digest(payload),
                        pair=pair_trial.PLAN, separator=separator_trial.PIN, triggers=sorted(separator.FAILED))
    return command, payload, registration


def decode(raw, *, fixture=False):
    lines = raw.decode("ascii").splitlines()
    require(raw.endswith(b"\n") and len(lines) == 4 and lines[-1] == "E 1", "incomplete run")

    def numeric(line, code, names):
        head, *fields = line.split(" ")
        require(head == code and len(fields) == len(names), "unexpected fields")
        return {k: java.numeric(v) for k, v in zip(names, fields, strict=True)}

    header = numeric(lines[0], "H", ("triples", "subjects", "predicates", "objects", "shared", "payload"))
    payload = header.pop("payload")
    n = header["triples"]
    require(0 < n <= 2_000_000_000 and all(0 < header[k] <= n for k in ("subjects", "predicates", "objects"))
            and header["shared"] <= min(header["subjects"], header["objects"]), "invalid domain")
    require(lines[1] == f"R 0 {n}" and (fixture or same(header, pair_plan.domain())), "incomplete graph")
    needed = 8 * sum(header[k]//64 + 1 for k in ("objects", "objects", "predicates"))
    require(payload == needed <= LIMITS["array_mib"] << 20, "different array allocation")
    facts = numeric(lines[2], "A", ("anchor", "members", "companion", "roots", "hits", "rows"))
    roots, hits, members = facts["roots"], facts["hits"], facts["members"]
    anchor, companion = facts["anchor"], facts["companion"]
    require(roots <= min(header["subjects"], hits) and anchor <= min(header["objects"], hits)
            and hits <= members and hits <= roots * anchor and members + companion <= n
            and (not hits or hits >= roots + anchor - 1)
            and facts["rows"] == hits * companion, "inconsistent cardinality")
    return dict(domain=header, payload=payload, **facts)


def trigger(folder):
    """Do not visit the graph when the independent separator already produced a scalar."""
    receipt, plan_record, rows = separator_comparison.read(folder)
    require(LABEL in plan_record["focus"], "outside frozen coverage")
    status = {method: rows[LABEL][method]["status"] for method in separator.ARMS}
    return dict(separator=receipt, status=status, needed=all(s in separator.FAILED for s in status.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "tool", "directory"):
        cli.add_argument(key, type=Path)
    args = cli.parse_args()
    args.directory.mkdir()
    print(json.dumps(prepare(args.source, args.tool, args.directory)[2], indent=2, sort_keys=True))
