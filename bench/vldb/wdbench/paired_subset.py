#!/usr/bin/env python3
"""Run one authenticated WDBench subset with diagnostics, or a separate untraced timing pass."""

import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import time

from dispatch import BID_SCHEDULES, CALIBRATED, CONCAVE, batches
from paired_cases import FULL, PINS, check_reference, encoded, select
from paired_trace import TRACE_LIMIT, physical_summary, traced
from prepare import manifest
import run
from worker import (ANCHOR_POLICIES, CRJ_MODIFIERS, DISJOINT_POLICIES, MODIFIER_FIELDS, SUBSET_CONTROLS,
                    check_chain, physical_controls, physical_options, session)

CRJ = ("forward", "reverse", "heuristic", "independent", "paired", "meeting", "auto", "observe", *BID_SCHEDULES)


def checksum(path):
    state = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            state.update(chunk)
    return state.hexdigest()


def modifiers(args):
    return {field: getattr(args, k) for k, field in MODIFIER_FIELDS.items() if getattr(args, k, None) is not None}


def receipt(args, panel, selected, workers):
    data = manifest(selected, "subset")
    boot = Path("/proc/sys/kernel/random/boot_id")
    data.update(
        **run.graph(False), format=getattr(args, "collector_format", "wdbench-subset-v1"), panel=panel,
        full_manifest_sha256=FULL, case_list_sha256=PINS[panel],
        phase="timing" if args.timing else "diagnostic", requested_anchor=args.anchor or "baseline",
        expected_triples=args.expected_triples, graph_check="cardinality only",
        manifest_sha256=checksum(args.store / "MANIFEST"), binaries={k: checksum(v) for k, v in workers.items()},
        timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), system=platform.system(),
        kernel=platform.release(), boot=boot.read_text().strip() if boot.exists() else None,
        rayon_num_threads=os.environ.get("RAYON_NUM_THREADS"), stats=False, cache_mib=args.cache_mb,
        timeout_s=args.timeout, grace_s=args.grace, memory_mib=args.memory_mb,
        max_rows=args.max_rows, max_bytes=args.max_bytes,
    )
    data.update(modifiers(args))
    if getattr(args, "verify_chain_budget", False):
        data["verify_chain_budget"] = True
    if physical := physical_controls(args):
        data["physical"] = physical
    if getattr(args, "disjoint", None):
        data["crj_disjoint"] = args.disjoint
    if args.anchor:
        data["crj_anchor"] = args.anchor
    if args.crj:
        data.update(crj=args.crj, dispatch_log=not args.timing)
    if args.crj_tape:
        data["crj_tape"] = "private-events-v1"
    if args.blank_node_check:
        data["blank_node_check"] = args.blank_node_check
    if args.cgroup:
        data["cgroup_v2"] = args.cgroup.controls
    return data


@contextmanager
def connect(mode, binary, args):
    if args.timing:
        with session(mode, binary, args) as worker:
            yield worker, None
    else:
        with traced(mode, binary, args) as pair:
            yield pair


def tape_fields(batch):
    if (type(batch["probe_ns"]) is not int or batch["probe_ns"] < 0
            or any(type(batch[k]) is not bool for k in ("trace_omitted", "predicate_known"))):
        raise ValueError("invalid diagnostic counters")
    if batch.get("fallback") and not batch["trace_omitted"]:
        raise ValueError("refused CRJ attempt cannot publish a tape")
    fields = {k: batch[k] for k in ("scheduler_ns", "probe_ns", "trace_omitted", "predicate_known")}
    if "trace_profile" in batch or "trace_status" in batch:
        status = batch.get("trace_status")
        if (batch.get("trace_profile") != "expanded-v1"
                or status not in ("complete", "declined", "event_limit", "pair_limit", "omitted",
                                  "incomplete", "write_error")
                or batch["trace_omitted"] is not (status != "complete")):
            raise ValueError("invalid expanded trace status")
        fields.update(trace_profile="expanded-v1", trace_status=status)
    return fields


def tape_receipt(args, offset, log_start):
    # The serialized IDs request has returned or its process has stopped.
    # Keep private term IDs in the sibling directory. Only publish a range,
    # a digest and allowlisted per-batch instrumentation.
    state = hashlib.sha256()
    lines = 0
    complete = True
    with args.trace_path.open("rb") as f:
        f.seek(offset)
        while chunk := f.read(1 << 20):
            state.update(chunk)
            lines += chunk.count(b"\n")
            complete = chunk.endswith(b"\n")
        length = f.tell() - offset
    with args.dispatch_path.open("rb") as f:
        f.seek(log_start)
        raw = f.read(TRACE_LIMIT + 1)
    if len(raw) > TRACE_LIMIT:
        raise ValueError("oversized dispatch")
    clocks = [tape_fields(b) for b in batches(raw.splitlines(keepends=True), args.crj)]
    statuses = [b["trace_status"] for b in clocks if "trace_status" in b]
    tape = dict(offset=offset, bytes=length, sha256=state.hexdigest(), records=lines, batches=clocks)
    # Every non-omitted batch on this serialized request must contribute
    # exactly one record, including the legacy profile. A completed private
    # write followed by a missing dispatch must never become an orphan.
    published = sum(not b["trace_omitted"] for b in clocks)
    if not complete or len(statuses) not in (0, len(clocks)) or published != lines:
        tape["error"] = "malformed_crj_tape"
    return tape


def sample(worker, capture, args, case, expected):
    if capture:
        capture.begin()
    if args.crj_tape:
        offset = args.trace_path.stat().st_size
        log_start = args.dispatch_path.stat().st_size
    record, body = worker.ask(case.query)
    if capture:
        controls = physical_controls(args)
        if getattr(args, "disjoint", None):
            controls["disjoint"] = args.disjoint
        if getattr(args, "verify_chain_budget", False) or getattr(args, "memory_chain", None):
            # None denotes an explicit no-budget control. Omission preserves
            # historical workers where the physical selector alone could run.
            controls["memory_chain"] = args.memory_chain
        record["trace"] = capture.finish(args.anchor or "baseline", args.crj, controls)
        if args.crj_tape:
            try:
                tape = record["crj_tape"] = tape_receipt(args, offset, log_start)
                if "error" in tape:
                    record["trace"]["error"] = tape["error"]
            except (KeyError, TypeError, ValueError, OSError):
                record["trace"]["error"] = "malformed_crj_tape"
        for key in ("ids_ns", "http_ns", "wall_ns"):
            record.pop(key, None)
    if body is not None:
        record.update(run.check_body(body, case.variables, args.max_rows, record.get("id_rows"), args.blank_node_check))
        record["bytes"] = len(body)
    record.update(case=case.key, mode=worker.mode, reference=run.compare(record, expected.get(case.key)))
    return record


def process(rows):
    result = dict(attempted=len(rows), statuses=Counter(r["status"] for r in rows),
                  reference=Counter(r["reference"] for r in rows))
    traces = [row["trace"] for row in rows if "trace" in row]
    if traces:
        if any("physical" in trace for trace in traces):
            result["physical"] = physical_summary(traces)
        states = Counter(b["trace_status"] for r in rows for b in r.get("crj_tape", {}).get("batches", ())
                         if "trace_status" in b)
        if states:
            result["crj_tape_statuses"] = states
        markers = [event for t in traces for event in t.get("handoffs", ())]
        batches = [event for t in traces for event in t.get("batches", ())]
        result.update(
            trace_errors=Counter(t["error"] for t in traces if t["error"]),
            no_plan=sum(t.get("plans") == {} for t in traces),
            no_marker=sum(t.get("handoffs") == [] for t in traces),
            crj_queries=sum(bool(t.get("batches")) for t in traces),
            handoff_queries=sum(bool(t.get("handoffs")) for t in traces),
            observed=Counter(m["observed"] for m in markers), outcomes=Counter(m["outcome"] for m in markers),
            stopped=Counter(m["stopped"] for m in markers), crj_reasons=Counter(b["reason"] for b in batches),
            crj_strategies=Counter(b["strategy"] for b in batches), crj_fallback=sum(b["fallback"] for b in batches),
            crj_edges=sum(b["edges"] for b in batches), crj_seeks=sum(b["seeks"] for b in batches),
        )
    return result


def finalize(output, selected, records, data):
    coverage = run.coverage(selected, records)
    (output / "coverage.json").write_bytes(encoded(coverage))
    groups = {}
    for mode, ledger in records.items():
        by_start = defaultdict(list)
        for row in ledger.values():
            by_start[row["start"]].append(row)
        groups[mode] = dict(all=process(ledger.values()), workers={i: process(rows) for i, rows in by_start.items()})
    files = ["receipt.json", "coverage.json", "samples.jsonl", "cgroups.jsonl"]
    summary = dict(
        format=data["format"], panel=data["panel"], phase=data["phase"], modes=groups,
        requested_anchor=data["requested_anchor"], requested_crj=data.get("crj"),
        assigned_per_mode=len(selected), all_attempted=all(len(rows) == len(selected) for rows in records.values()),
        inputs_sha256={k: checksum(output / k) for k in files if (output / k).exists()},
    )
    if requested := {k: data[k] for k in MODIFIER_FIELDS.values() if k in data}:
        summary["requested_modifiers"] = requested
    if "crj_disjoint" in data:
        summary["requested_disjoint"] = data["crj_disjoint"]
    if "physical" in data:
        summary["requested_physical"] = data["physical"]
    (output / "summary.json").write_bytes(encoded(summary))
    return coverage["all"], summary


def collect(args):
    panel, selected = select(args.source, args.case_list)
    workers = {mode: getattr(args, mode).resolve() for mode in ("http", "ids") if getattr(args, mode)}
    data = receipt(args, panel, selected, workers)
    expected = run.reference(args.reference, data)
    check_reference(data)
    if args.crj_tape and panel != "crj":
        raise ValueError("--crj-tape requires the registered crj panel")
    args.output.mkdir()
    if args.crj_tape:
        private = args.output.with_name(args.output.name + ".private").resolve()
        private.mkdir(mode=0o700)
        args.trace_path = private / "events.trace"
        args.trace_path.touch(mode=0o600, exist_ok=False)
    (args.output / "receipt.json").write_bytes(encoded(data))
    records = {mode: {} for mode in workers}
    try:
        with (args.output / "samples.jsonl").open("x") as out:
            for mode, binary in workers.items():
                with connect(mode, binary, args) as (worker, capture):
                    for case in selected:
                        record = sample(worker, capture, args, case, expected)
                        if mode == "ids" and "http" in records:
                            record["cross_mode"] = run.agreement(record, records["http"][case.key])
                        records[mode][case.key] = record
                        print(json.dumps(record, separators=(",", ":")), file=out, flush=True)
    finally:
        totals, summary = finalize(args.output, selected, records, data)
    print(json.dumps(totals, sort_keys=True))
    if any(group["all"].get("trace_errors") for group in summary["modes"].values()):
        return 2
    return int(any(n for k, n in totals.items() if k.endswith(".mismatch")))


def parser(description=__doc__, disjoint=DISJOINT_POLICIES):
    cli = argparse.ArgumentParser(description=description)
    cli.add_argument("source", type=Path)
    cli.add_argument("store", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--case-list", required=True, help="a pinned JSON file or " + ", ".join(PINS))
    cli.add_argument("--anchor", choices=("baseline", *ANCHOR_POLICIES), default="baseline")
    cli.add_argument("--crj", choices=CRJ, help="independent CRJ policy")
    cli.add_argument("--disjoint", choices=disjoint, help="empty-star or self-loop guard")
    for field, modes in {**CRJ_MODIFIERS, **SUBSET_CONTROLS}.items():
        cli.add_argument("--" + field.replace("_", "-"), choices=modes)
    cli.add_argument("--timing", action="store_true", help="separate untraced pass")
    cli.add_argument("--crj-tape", action="store_true",
                     help="write private CRJ IDs to OUTPUT.private/events.trace for diagnostic replay")
    cli.add_argument("--http", type=Path)
    cli.add_argument("--ids", type=Path)
    cli.add_argument("--reference", type=Path)
    run.blank_node_option(cli)
    physical_options(cli)
    cli.add_argument("--timeout", type=float, default=60)
    cli.add_argument("--grace", type=float, default=2)
    cli.add_argument("--startup-timeout", type=float, default=300)
    cli.add_argument("--memory-mb", type=int, default=1024)
    cli.add_argument("--cache-mb", type=int, default=6144)
    cli.add_argument("--max-rows", type=int, default=100_000)
    cli.add_argument("--max-bytes", type=int, default=32 << 20)
    cli.add_argument("--cgroup-parent", type=Path)
    cli.add_argument("--cgroup-memory-mb", type=int)
    return cli


def execute(cli, args):
    try:
        check_chain(args.memory_chain, args.chain)
    except ValueError as exc:
        cli.error(str(exc))
    if any(getattr(args, k) for k in CRJ_MODIFIERS) and args.crj not in ("meeting", "auto"):
        cli.error("--support, --closed and --bridge require --crj meeting or --crj auto")
    if args.crj_tape and (modifiers(args) or args.disjoint):
        cli.error("--crj-tape cannot price modified path or disjoint diagnostics")
    if args.crj_tape and (args.timing or not args.ids or args.http or args.crj not in ("paired", "meeting")):
        cli.error("--crj-tape requires a diagnostic IDs-only run with --crj paired or meeting")
    if args.anchor == "baseline":
        args.anchor = None
    args.trace_plan = not args.timing
    args.expected_triples = run.TRIPLES
    if not (args.http or args.ids) or (args.timing and args.crj == "observe"):
        cli.error("provide one or both workers, with observe restricted to diagnostics")
    if not (args.store / "MANIFEST").is_file() or (args.store / "CURRENT").exists():
        cli.error("expected a bare immutable build-disk store")
    if (not all(math.isfinite(n) for n in (args.timeout, args.grace, args.startup_timeout)) or args.grace < 0
            or min(args.timeout, args.startup_timeout, args.memory_mb, args.cache_mb, args.max_rows, args.max_bytes) <= 0):
        cli.error("invalid time or resource limit")
    if (args.cgroup_parent is None) != (args.cgroup_memory_mb is None):
        cli.error("provide both cgroup options")
    args.cgroup = run.Budget(args.cgroup_parent, args.cgroup_memory_mb) if args.cgroup_parent else None
    return collect(args)


def main(argv=None):
    cli = parser()
    return execute(cli, cli.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
