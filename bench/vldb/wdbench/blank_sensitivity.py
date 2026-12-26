"""Evaluate a separate path-first sensitivity without exporting any reference."""

import argparse
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
import re
import sys
import tempfile

from . import blank_reference as primary
from audit_pack import LIMITS, encoded, parse, require, same
from prepare import digest
from worker import session


CONTROLS = ("c2rpqs/500", "c2rpqs/489", "c2rpqs/193")
ROOT = primary.java.RESULTS / "wd-blank-sensitivity"
REGISTRATION = "bbd7c56e01f11d6f912b156352e7a90c613f6a499057db2c586ec79a33f13683"
IRI = rb'<[^<>\x00-\x20"{}|^\x60\\]+>'
TRIPLE = rb"(?:\?x1|" + IRI + rb") " + IRI + rb" (?:\?x[234]|" + IRI + rb") \. "
EDGE = rb"(?:" + IRI + rb"|\(" + IRI + rb"\)\*)/\(" + IRI + rb"\)[*+]"
FORM = re.compile(rb"SELECT \* WHERE \{ (?P<bgp>(?:" + TRIPLE + rb"){1,3})"
                  rb"(?P<path>\?x1 \(" + EDGE + rb"\) " + IRI + rb" \.) +\}")


def path_first(case):
    """Restrict the transformation to an inner join on the path's only visible variable."""
    match = FORM.fullmatch(case.query)
    require(case.category == "c2rpqs" and match and match["bgp"].startswith(b"?x1 "), "out-of-scope query")
    query = b"SELECT * WHERE { { SELECT * WHERE { " + match["path"] + b" } } " + match["bgp"] + b"}"
    moved = replace(case, query=query)
    require(moved.variables == case.variables and moved.key == case.key, "changed projection")
    return moved


def register(source):
    base, _ = primary.registered(source)
    pool = {c.key: c for c in primary.pinned(source)}
    raw = (primary.java.RESULTS / "vldb-wave75/derived.json").read_bytes()
    pin = base["inputs_sha256"]["bench/results/vldb-wave75/derived.json"]
    require(digest(raw) == pin, "control source changed")
    prior = parse(raw)["modes"]["jena"]["outcomes"]
    controls = {k: prior[k] for k in CONTROLS}
    targets = {k: v for k, v in base["targets"].items() if v["witness"] == "hdt_path_count"}
    require(len(targets) == 14 and controls.keys().isdisjoint(targets), "different path panel")
    order = [*controls, *targets]
    moved = [path_first(pool[k]) for k in order]
    plan = dict(format="wdbench-blank-path-first-plan-v1", primary_registration=primary.REGISTRATION,
                graph=base["graph"], limits=base["limits"], blank_node_check=base["blank_node_check"],
                order=order, controls=controls, targets=targets,
                original_sha256={k: digest(pool[k].query) for k in order},
                path_first_sha256={c.key: digest(c.query) for c in moved})
    return plan, moved


def registered(source):
    plan, selected = register(source)
    raw = (ROOT / "registration.json").read_bytes()
    require(digest(raw) == REGISTRATION and raw == encoded(plan), "changed sensitivity registration")
    return plan, selected


def report(plan, selected, samples):
    checked = primary.summarize(plan, selected, samples)
    # Deliberately omit the runner reference format, including its top-level answers field.
    targets = {k: {"status": v} for k, v in checked["outcomes"].items()}
    for sample in samples:
        key = sample["case"]
        if key in checked["answers"]:
            targets[key].update(typed=sample["typed"], blank_nodes=sample["blank_nodes"])
    return dict(format="wdbench-blank-path-first-observations-v1", registration_sha256=REGISTRATION,
                controls=checked["controls"], coverage=checked["coverage"]["all"], path_first=targets)


def replay(source, output):
    plan, selected = registered(source)
    meta = (output / "runtime.json").read_bytes()
    runtime = parse(meta)
    require(runtime["path_first_registration"] == REGISTRATION, "mislabelled run")
    primary.check_runtime(runtime["mapped_worker"], plan)
    raw = (output / "samples.jsonl").read_bytes()
    require(raw.endswith(b"\n"), "unterminated ledger")
    rows = [parse(line) for line in raw.splitlines()]
    for row in rows:
        require(row.pop("evaluated_sha256") == plan["path_first_sha256"][row["case"]], "wrong query")
    result = report(plan, selected, rows)
    result.update(runtime_sha256=digest(meta), samples_sha256=digest(raw))
    return result


def collect(args):
    plan, selected = registered(args.source)
    args.output.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix="wd-path-first-") as folder:
        meta = primary.runtime(args, folder)
        primary.check_runtime(meta, plan)
        record = dict(path_first_registration=REGISTRATION, mapped_worker=meta)
        (args.output / "runtime.json").write_bytes(encoded(record))
        with (args.output / "samples.jsonl").open("x") as stream, session(
                "jena", args.java, args, primary.MappedJena) as worker:
            blocked = False
            for case in selected:
                if blocked and case.key not in plan["controls"]:
                    break
                sample = primary.observe(worker, case, plan)
                if case.key in plan["controls"] and primary.outcome(sample, plan) != "ok":
                    blocked = True
                sample.update(evaluated_sha256=digest(case.query))
                print(json.dumps(sample, separators=(",", ":")), file=stream, flush=True)
    (args.output / "observations.json").write_bytes(encoded(replay(args.source, args.output)))


def compare(result, baseline):
    """Compare the same IDs only. Retain every single-arm failure and both bags on disagreement."""
    require(all(v == "ok" for v in baseline["controls"].values()), "primary controls failed")
    rows = {}
    for key, alternate in result["path_first"].items():
        original = baseline["answers"].get(key)
        changed = alternate.get("typed")
        if original is not None and changed is not None:
            observed = "agree" if same(original, changed) else "disagree"
        elif original is not None:
            observed = "original_only"
        else:
            observed = "path_first_only" if changed is not None else "neither"
        rows[key] = dict(comparison=observed, original_status=baseline["outcomes"][key],
                         path_first_status=alternate["status"], original_typed=original, path_first_typed=changed)
    return dict(original_sha256=digest(encoded(baseline)), observations_sha256=digest(encoded(result)),
                counts=Counter(row["comparison"] for row in rows.values()), cases=rows)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    registration = commands.add_parser("register")
    acquire = commands.add_parser("collect")
    verify = commands.add_parser("verify")
    for parser in (registration, acquire, verify):
        parser.add_argument("source", type=Path, help="verified checkout with Queries/")
    for parser in (acquire, verify):
        parser.add_argument("output", type=Path)
    verify.add_argument("--primary", type=Path, help="also compare with a verified original-query capture")
    for name in ("store", "index", "tool"):
        acquire.add_argument("--" + name, required=True, type=Path)
    acquire.add_argument("--heap-mb", type=int, default=4096)
    acquire.set_defaults(fixture_triples=None, startup_timeout=300, timeout=LIMITS["timeout_s"],
                         grace=LIMITS["grace_s"], max_rows=LIMITS["max_rows"], max_bytes=LIMITS["max_bytes"])
    args = cli.parse_args()
    if args.command == "register":
        sys.stdout.buffer.write(encoded(register(args.source)[0]))
        return 0
    if args.command == "collect":
        primary.hdt.validate(cli, args)
        collect(args)
    result = replay(args.source, args.output)
    require((args.output / "observations.json").read_bytes() == encoded(result), "changed observation record")
    ok = all(v == "ok" for v in result["controls"].values())
    if args.command == "verify" and args.primary:
        result = compare(result, primary.verify(args.source, args.primary))
        ok = ok and not result["counts"]["disagree"]
    sys.stdout.buffer.write(encoded(result))
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
