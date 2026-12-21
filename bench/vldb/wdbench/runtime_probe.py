#!/usr/bin/env python3
"""Exercise reservation limits, physical spills, complete typed results and worker reuse."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
from types import SimpleNamespace

from budget_report import records, validate
from prepare import digest
from run import canonical, check_body
from worker import session


LARGE = 40000
SMALL = 4096
GROUPS = 16
ARMS = [(m, label) for m in (3, 64) for label in ("disabled", "accounted", "forced")]
QUERIES = {
    "lookup": b"SELECT ?o WHERE { <urn:s00001> <urn:p> ?o }",
    "order": b"SELECT ?s WHERE { ?s <urn:sample> ?g } ORDER BY DESC(?s)",
    "counts": b"SELECT ?g (COUNT(*) AS ?n) WHERE { ?s <urn:sample> ?g } GROUP BY ?g",
    "wide": b"SELECT ?s (GROUP_CONCAT(?o) AS ?all) WHERE { ?s <urn:p> ?o } GROUP BY ?s",
}
ORDER = (*QUERIES, "lookup")


def fixture():
    for i in range(LARGE):
        yield f'<urn:s{i:05}> <urn:p> "v{i}" .'
        if i < SMALL:
            yield f'<urn:s{i:05}> <urn:sample> <urn:g{i % GROUPS}> .'


def source_bytes():
    return ("\n".join(fixture())+"\n").encode()


def expected():
    def signature(names, rows, ordered=False):
        result = dict(head=dict(vars=names), results=dict(bindings=rows))
        return canonical(json.dumps(result).encode(), ordered)

    def subject(i):
        return dict(type="uri", value=f"urn:s{i:05}")

    integer = dict(type="literal", value=str(SMALL//GROUPS),
                   datatype="http://www.w3.org/2001/XMLSchema#integer")
    return dict(
        lookup=signature(["o"], [dict(o=dict(type="literal", value="v1"))]),
        order=signature(["s"], [dict(s=subject(i)) for i in reversed(range(SMALL))], True),
        counts=signature(["g", "n"], [dict(g=dict(type="uri", value=f"urn:g{i}"), n=integer)
                                      for i in range(GROUPS)]),
        wide=signature(["s", "all"], [dict(s=subject(i), all=dict(type="literal", value=f"v{i}"))
                                        for i in range(LARGE)]),
    )


def run(binary, config):
    attempts = []
    with session("ids", binary, config) as worker:
        for key in ORDER:
            sample, body = worker.ask(QUERIES[key])
            if body is not None:
                variables = set(re.findall(r"\?(\w+)", QUERIES[key].decode().split(" WHERE ")[0]))
                if key == "wide":
                    variables = {"s", "all"}
                sample.update(check_body(body, variables, config.max_rows, sample["id_rows"]))
                if key == "order" and sample["status"] == "ok":
                    sample["typed"] = canonical(body, True)
            attempts.append(dict(case=key, status=sample["status"], start=sample["start"],
                                 typed=sample.get("typed")))
    return attempts


def capture(args):
    os.umask(0o077)
    os.environ["RAYON_NUM_THREADS"] = "2"
    args.private.mkdir(mode=0o700)
    source, store = args.private / "fixture.nt", args.private / "store"
    source.write_bytes(source_bytes())
    subprocess.run([args.builder, "build-disk", source, store, "--build-external"], check=True)
    runs = []
    for memory, kind in ARMS:
        force = 100 if kind == "forced" else None
        log = None
        if kind != "disabled":
            log = args.private / f"budget-{memory}-{kind}.jsonl"
            log.touch(exist_ok=False)
        cfg = SimpleNamespace(store=store, cache_mb=32, timeout=60, grace=2, startup_timeout=120,
                              memory_mb=memory, max_rows=100000, max_bytes=64 << 20, expected_triples=LARGE+SMALL,
                              memory_log=log, memory_spill_rows=force)
        samples = run(args.binary, cfg)
        row = dict(memory_mib=memory, mode=kind, samples=samples)
        runs.append(row)
        # Keep completed requests even if a later worker or receipt fails.
        with (args.private / "completed.jsonl").open("a") as sink:
            print(json.dumps(row, sort_keys=True), file=sink)
        if log is not None:
            reports = records(log, len(samples), memory, force)
            for sample, report in zip(samples, reports, strict=True):
                sample["memory"] = report
    receipt = dict(revision=args.revision, graph_sha256=digest(source_bytes()),
                   manifest_sha256=digest((store / "MANIFEST").read_bytes()),
                   builder_sha256=digest(args.builder.read_bytes()), binary_sha256=digest(args.binary.read_bytes()),
                   queries={k: digest(v) for k, v in QUERIES.items()}, runs=runs)
    with (args.private / "receipt.json").open("x") as sink:
        print(json.dumps(receipt, indent=2, sort_keys=True), file=sink)


def check_spill(report, key, failed, force):
    # Records are a sequence number and two (ORDER BY) or four (GROUP_CONCAT)
    # identifier slots, each eight bytes. COUNT bypasses the blocking spool.
    written = 0
    if key == "wide" and (failed or force):
        written = LARGE * 5 * 8
    if key == "order" and force:
        written = SMALL * 3 * 8
    if (report["spill_bytes"] != written or report["peak_spill_bytes"] != written
            or report["aborted_spill_bytes"] != (written if failed else 0)):
        raise ValueError("scratch run length, simultaneous size or termination mismatch")


def verify(receipt):
    keys = {"revision", "graph_sha256", "manifest_sha256", "builder_sha256", "binary_sha256", "queries", "runs"}
    if (set(receipt) != keys or not re.fullmatch("[0-9a-f]{40}", receipt["revision"])
            or receipt["graph_sha256"] != digest(source_bytes())
            or any(not re.fullmatch("[0-9a-f]{64}", receipt[k]) for k in keys if k.endswith("_sha256"))
            or receipt["queries"] != {k: digest(v) for k, v in QUERIES.items()}):
        raise ValueError("unexpected runtime experiment")
    answers = expected()
    summary = {}
    statuses = {}
    for run_record, (memory, mode) in zip(receipt["runs"], ARMS, strict=True):
        if (set(run_record) != {"memory_mib", "mode", "samples"}
                or run_record["memory_mib"] != memory or run_record["mode"] != mode):
            raise ValueError("changed experiment design")
        counts = Counter()
        measured = mode != "disabled"
        fields = {"case", "status", "typed", "start"} | ({"memory"} if measured else set())
        for i, (row, key) in enumerate(zip(run_record["samples"], ORDER, strict=True), 1):
            if (set(row) != fields or row["case"] != key
                    or type(row["start"]) is not int or row["start"] != 1):
                raise ValueError("unexpected request sequence or worker restart")
            failed = key == "wide" and memory == 3
            if row["status"] == "ok" and not failed:
                if row["typed"] != answers[key] or type(row["typed"][0]) is not int:
                    raise ValueError("answer mismatch")
            elif row["status"] != "memory_limit" or not failed or row["typed"] is not None:
                raise ValueError("unexpected noncompletion")
            if mode == "disabled":
                statuses[memory, i] = row["status"]
            if mode == "accounted" and statuses[memory, i] != row["status"]:
                raise ValueError("profiling changed execution status")
            counts[row["status"]] += 1
            if measured:
                report = row["memory"]
                validate(report, i, memory, 100 if mode == "forced" else None)
                check_spill(report, key, failed, mode == "forced")
                if failed and not (report["refusals"] and report["unwound_bytes"]):
                    raise ValueError("memory refusal missing from accounting")
                for name in ("admitted_bytes", "unwound_bytes", "refusals", "materialized_rows",
                             "flat_rows", "spill_bytes", "aborted_spill_bytes"):
                    counts[name] += report[name]
                for name in ("peak_reserved_bytes", "peak_spill_bytes"):
                    counts[name] = max(counts[name], report[name])
        summary[f"{memory}-{mode}"] = counts
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    private = commands.add_parser("capture")
    for key in ("builder", "binary", "private"):
        private.add_argument(key, type=Path)
    private.add_argument("--revision", required=True)
    check = commands.add_parser("report")
    check.add_argument("receipt", type=Path)
    args = parser.parse_args()
    if args.action == "capture":
        capture(args)
    else:
        print(json.dumps(verify(json.loads(args.receipt.read_bytes())), sort_keys=True, indent=2))
