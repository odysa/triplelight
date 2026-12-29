"""Replay strict Apache Jena records. Raw order and SPARQL legality are separate."""

import argparse
from collections import Counter
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model import HERE, RUNTIME, SUITE, check, digest, file_hash, panel, parse, score, srj, wire

MODES = ("strict", "legacy")

FLAGS = ["-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC", "-Xms32m", "-Xmx512m",
         "-XX:-UsePerfData", "-Dfile.encoding=UTF-8", "-Duser.timezone=UTC"]
SOURCES = ("UnionJena.java", "capture.py", "suite.py", "model.py", "verify.py", "runtime.sha256")


def runtime():
    raw = (HERE/"runtime.sha256").read_bytes()
    check(digest(raw) == RUNTIME, "changed runtime inventory")
    files = [line.split("  ") for line in raw.decode("ascii").splitlines()]
    check(len(files) == 41 and [key for _, key in files[:2]] == ["bin/java", "bin/javac"], "JDK pins")
    return files


def inventory(folder):
    files = ("ledger.tsv", "java.stderr")
    paths = [folder/name for name in files]
    check((folder/"bodies").is_dir() and not (folder/"bodies").is_symlink(), "missing answer folder")
    paths += sorted((folder/"bodies").iterdir())
    check(all(p.is_file() and not p.is_symlink() for p in paths), "nonregular capture object")
    return {str(p.relative_to(folder)): file_hash(p) for p in paths}


def inputs(pressure, scale=1, mode='strict'):
    data, cases, expected, strict = panel(pressure, scale)
    check(mode in MODES, "unknown IRI policy")
    plan = dict(mode=mode, pressure=pressure, scale=scale, graph=digest(data), triples=data.count(b"\n"),
                bundle=digest(wire(cases)), queries={k: digest(c["query"].encode()) for k, c in cases.items()})
    return plan, data, cases, expected, strict


def source():
    pins = {name: file_hash(HERE/name) for name in SOURCES}
    check(pins["suite.py"] == SUITE and pins["runtime.sha256"] == RUNTIME, "inputs changed")
    return pins


def answers(records, directory, plan, expected, strict):
    check(len(records) >= 2 and records[0] == ["engine", "5.4.0", "21", "1", "true"], "runtime version")
    roster = sorted(plan["queries"])
    if records[1] == ["abort", "org.apache.jena.riot.RiotException"]:
        check(len(records) == 2 and not list(directory.iterdir()), "unexplained graph failure")
        return [dict(case=k, semantic=False, registered=False, status="blocked",
                     reason=records[1][1]) for k in roster], 1, None
    check(len(records[1]) == 4 and records[1][:3] == ["graph", plan["graph"], str(plan["triples"])],
          "graph or triple count")
    warnings = int(records[1][3])
    check((0 < warnings <= 3 * plan["triples"]) if plan["mode"] == "legacy" else warnings == 0,
          "IRI warning policy")
    check(len(records) == len(roster) + 3, "incomplete ARQ ledger")
    check({p.name for p in directory.iterdir()} == {q+".srj" for q in roster}, "response set")
    errors, outcomes = 0, []
    for fields, key in zip(records[2:-1], roster, strict=True):
        check(len(fields) == 7 and fields[:3] == ["query", key, plan["queries"][key]], "query drift")
        status, raw_sha, size, why = fields[3:]
        raw = (directory/(key+".srj")).read_bytes()
        check(digest(raw) == raw_sha and str(len(raw)) == size, "raw response drift")
        observation = dict(case=key, status=status, body_sha256=raw_sha, bytes=len(raw))
        if status != "ok":
            check(status in ("timeout", "error") and why != "-", "failure category")
            observation.update(semantic=False, registered=False, reason=why)
            errors += 1
        else:
            check(why == "-", "reason on success")
            try:
                observation.update(score(key, srj(raw), expected, strict))
            except (ValueError, TypeError, OverflowError, RecursionError) as e:
                observation.update(semantic=False, registered=False, reason=str(e))
        outcomes.append(observation)
    check(records[-1] == ["end", str(errors)], "wrong ARQ exit record")
    return outcomes, errors, warnings


def review(folder, pressure=None, scale=None, mode=None):
    check(not folder.is_symlink(), "receipt link")
    check({p.name for p in folder.iterdir()} == {"bodies", "context.json", "ledger.tsv", "java.stderr"},
          "unexpected receipt member")
    context = parse((folder/"context.json").read_bytes())
    check(set(context) == {"inputs", "runtime", "sources", "receipts", "exit", "verified_after"},
          "context schema")
    actual = context["inputs"]["pressure"]
    check(pressure is None or actual == pressure, "unexpected profile")
    actual_scale = context["inputs"]["scale"]
    check(scale is None or actual_scale == scale, "unexpected scale")
    policy = context["inputs"]["mode"]
    check(mode is None or mode == policy, "unexpected IRI policy")
    plan, _, _, expected, strict = inputs(actual, actual_scale, policy)
    check(wire(plan) == wire(context["inputs"]), "input commitments")
    check(context["sources"] == source() and context["verified_after"] is True, "source or postflight")
    check(context["receipts"] == inventory(folder), "capture inventory")
    machine = context["runtime"]
    check(set(machine) == {"flags", "jdk", "jars", "same_jdk"}, "runtime schema")
    check(machine["flags"] == FLAGS and machine["jars"] == 39, "runtime configuration")
    pinned = {name: sha for sha, name in runtime()[:2]}
    check(set(machine["jdk"]) == set(pinned) and all(re.fullmatch("[a-f0-9]{64}", s) for s in machine["jdk"].values()), "JDK")
    check(machine["same_jdk"] is (machine["jdk"] == pinned), "false JDK attribution")
    raw = (folder/"ledger.tsv").read_bytes()
    check(raw.endswith(b"\n") and b"\r" not in raw, "ledger terminators")
    records = [line.split("\t") for line in raw.decode("ascii").splitlines()]
    results, errors, warnings = answers(records, folder/"bodies", plan, expected, strict)
    check(type(context["exit"]) is int and context["exit"] == int(errors != 0), "JVM termination")
    summary = dict(pressure=actual, scale=actual_scale, triples=plan["triples"], queries=len(results),
                   mode=policy, warnings=warnings,
                   statuses=dict(Counter(r["status"] for r in results)),
                   semantic=sum(r["semantic"] for r in results), registered=sum(r["registered"] for r in results),
                   rows=sum(r.get("rows", 0) for r in results),
                   failures=[r["case"] for r in results if not r["semantic"]],
                   other_legal_orders=[r["case"] for r in results if r["semantic"] and not r["registered"]],
                   same_jdk=machine["same_jdk"])
    return dict(summary=summary, results=results, context=file_hash(folder/"context.json"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipts", type=Path)
    parser.add_argument("--mode", choices=MODES)
    parser.add_argument("--scale", type=int)
    parser.add_argument("--pressure", type=int)
    args = parser.parse_args()
    report = review(args.receipts, args.pressure, args.scale, args.mode)
    sys.stdout.buffer.write(wire(report))
    return int(bool(report["summary"]["failures"]))


if __name__ == "__main__":
    raise SystemExit(main())
