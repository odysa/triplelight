#!/usr/bin/env python3
"""Linux timing series on a dedicated six-file store, one fresh process per registered case."""

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import sys
import time

import paired_subset as subset
from paired_cases import check_reference, encoded, require
from prepare import digest
import residency
import run
import worker

FORMAT = "wdbench-thermal-v1"
PANELS = ("crj", "bindings", "anchors-forced", "ids-tail")
START_FAILURES = {"startup_oom", "startup_timeout", "startup_failure"}
CGROUP_MIB = 12_288
DISJOINT = ("loop", "loop-guards")


class WorkerLost(Exception):
    """A dead process cannot supply a repeat in its own series."""


class SingleStart(worker.Worker):
    closed = None
    launched = False

    def start(self, **options):
        # Worker.ask can detect an exit after a successful reply and request
        # a new process. Refuse that request even when it races our next call.
        if self.launched:
            raise WorkerLost
        self.launched = True
        return super().start(**options)

    def stop(self, reason="complete"):
        active = self.leaf is not None
        outcome = super().stop(reason)
        if active:
            self.closed = outcome
        return outcome


def window(previous):
    if not previous:
        return "initial"
    if any(row["status"] != "ok" for row in previous):
        return "repeat_after_failure"
    return "warm"


def write_line(out, row):
    print(json.dumps(row, separators=(",", ":"), allow_nan=False), file=out, flush=True)


def launch(args, mode, binary, case, number, expected, ledger):
    """No launch or page observation inside an individual request clock."""
    before = residency.capture(args.store, True)
    key = dict(mode=mode, case=case.key, start=number)
    previous = []
    with worker.session(mode, binary, args, worker_type=SingleStart) as process:
        # The raw cgroup ledger and the samples share the per-mode launch number.
        process.starts = number - 1
        begin = time.monotonic_ns()
        try:
            process.start()
        except RuntimeError:
            if process.closed not in START_FAILURES:
                raise
        startup_end = time.monotonic_ns()
        ready = process.closed is None
        for i in range(args.repeats + 1):
            row = None
            if process.closed is None:
                try:
                    row = subset.sample(process, None, args, case, expected)
                except WorkerLost:
                    require(process.closed is not None, "missing worker exit")
            if row is None:
                entry = dict(key, repeat=i, window="blocked", cause=process.closed)
            else:
                require(row["start"] == number, "unexpected worker restart")
                entry = dict(key, repeat=i, window=window(previous), sample=row)
                previous.append(row)
            write_line(ledger, entry)
    stopped = time.monotonic_ns()
    require(process.closed is not None, "missing cgroup closure")
    after = residency.capture(args.store, False)
    series = dict(
        key, before=before, begin_ns=begin, startup_end_ns=startup_end, ready=ready,
        stopped_ns=stopped, reason=process.closed, after=after,
    )
    return series, previous


def register(args, workers, panel, selected):
    data = subset.receipt(args, panel, selected, workers)
    boot = data.pop("boot")
    require(boot and data["system"] == "Linux", "Linux boot identity required")
    data.update(
        format=FORMAT, repeats=args.repeats, startup_timeout_s=args.startup_timeout,
        boot_sha256=digest((boot + "\n").encode()),
        kernel_sha256=digest(data.pop("kernel").encode()),
    )
    expected = run.reference(args.reference, data)
    check_reference(data)
    require(data["cross_variant"] is False, "require a reference for the mapped store")
    return data, expected


def check_store(store):
    # Refuse aliases that might evict another user's or campaign's file pages.
    require(
        sys.platform == "linux" and not store.is_symlink()
        and {p.name for p in store.iterdir()} == set(residency.FILES),
        "expected only six files in a dedicated Linux store",
    )
    for name in residency.FILES:
        path = store / name
        require(not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1, "shared store file")
    with (store / "MANIFEST").open("rb") as stream:
        raw = stream.read(171)
    require(len(raw) == 170 and raw.startswith(b"RDFSNAP6\x1d\0"), "expected a four-order base")


def collect(args):
    check_store(args.store)
    require(not args.output.resolve().is_relative_to(args.store.resolve()), "output inside immutable store")
    panel, selected = subset.select(args.source, args.case_list)
    require(panel in PANELS, "unregistered thermal panel")
    workers = {m: getattr(args, m).resolve(strict=True) for m in ("http", "ids") if getattr(args, m)}
    data, expected = register(args, workers, panel, selected)
    args.output.mkdir()
    (args.output / "receipt.json").write_bytes(encoded(data))
    comparisons = Counter()
    with (args.output / "samples.jsonl").open("x") as samples, (args.output / "series.jsonl").open("x") as series:
        for mode, binary in workers.items():
            for number, case in enumerate(selected, 1):
                record, rows = launch(args, mode, binary, case, number, expected, samples)
                write_line(series, record)
                require(
                    all(
                        sample["boot"] == data["boot_sha256"]
                        and sample["manifest_sha256"] == data["manifest_sha256"]
                        for sample in (record["before"], record["after"])
                    ),
                    "boot or manifest changed",
                )
                comparisons.update(r["reference"] for r in rows)
                comparisons["blocked"] += args.repeats + 1 - len(rows)
                print(mode, case.key, record["reason"], len(rows), "cold", record["before"]["observed_cold"], flush=True)
    final, _ = register(args, workers, panel, selected)
    files = ["receipt.json", "series.jsonl", "samples.jsonl", "cgroups.jsonl"]
    hashes = {name: subset.checksum(args.output / name) for name in files}
    require(hashes["receipt.json"] == digest(encoded(data)), "registration changed")
    require(dict(final, timestamp=data["timestamp"]) == data, "end identity drift")
    (args.output / "end.json").write_bytes(encoded(dict(timestamp=final["timestamp"], inputs_sha256=hashes)))
    print(json.dumps(comparisons, sort_keys=True))
    return int(bool(comparisons["mismatch"]))


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "store", "output"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--case-list", required=True, help="pinned JSON file or " + ", ".join(PANELS))
    cli.add_argument("--ids", type=Path)
    cli.add_argument("--http", type=Path)
    cli.add_argument("--reference", type=Path, required=True)
    run.blank_node_option(cli)
    worker.physical_options(cli)
    cli.add_argument("--anchor", choices=("baseline", *worker.ANCHOR_POLICIES), default="baseline")
    cli.add_argument("--crj", choices=tuple(c for c in subset.CRJ if c != "observe"))
    cli.add_argument("--disjoint", choices=DISJOINT)
    cli.add_argument("--repeats", type=int, default=3, help="immediate repeats after the initial call")
    cli.add_argument("--timeout", type=float, default=60)
    cli.add_argument("--grace", type=float, default=2)
    cli.add_argument("--startup-timeout", type=float, default=300)
    cli.add_argument("--memory-mb", type=int, default=1024)
    cli.add_argument("--cache-mb", type=int, default=6144)
    cli.add_argument("--max-rows", type=int, default=100_000)
    cli.add_argument("--max-bytes", type=int, default=32 << 20)
    cli.add_argument("--cgroup-parent", type=Path, required=True)
    cli.add_argument("--cgroup-memory-mb", type=int, choices=(CGROUP_MIB,), default=CGROUP_MIB)
    cli.set_defaults(expected_triples=run.TRIPLES, timing=True, trace_plan=False, crj_tape=False)
    args = cli.parse_args(argv)
    if args.anchor == "baseline":
        args.anchor = None
    if not (args.ids or args.http):
        cli.error("supply --ids or --http or both")
    limits = (args.timeout, args.startup_timeout, args.memory_mb, args.cache_mb, args.max_rows, args.max_bytes)
    if args.repeats < 1 or not all(math.isfinite(x) for x in (*limits, args.grace)) or args.grace < 0 or min(limits) <= 0:
        cli.error("invalid repeats, deadline or cap")
    args.cgroup = run.Budget(args.cgroup_parent, args.cgroup_memory_mb)
    return collect(args)


if __name__ == "__main__":
    raise SystemExit(main())
