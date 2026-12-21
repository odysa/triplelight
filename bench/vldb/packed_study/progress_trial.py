#!/usr/bin/env python3
"""Run the V5 coverage study on fresh Linux workers or a warm development host."""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import time

from compare import build_stores, catalog, identities, layout, packed_tail, setup
from plan import ITEMS, LIMITS, SOURCE, TRIPLES
from progress_plan import POLICIES, calls, diagnostics, schedule
from layout_trials import require
from run_queries import canonical
from storage import boot_id, sha256, store_files
from worker import deadline, embedded, session, worker_env


def check_answer(row, body, expected):
    if body is not None:
        # This suite has no sliced or ordered results.
        row.update(bytes=len(body), typed=canonical(body, False))
        if row["typed"] != expected or row.get("id_rows", expected[0]) != expected[0]:
            row["status"] = "mismatch"
    elif row["status"] == "ok":
        row["status"] = "missing_body"


def measure(args, release, tag, texts, answers, emit):
    mode = tag["mode"]
    binary = release / ("wdbench-ids" if mode == "ids" else "triplelight")
    resident = layout.evict(args.store) if args.evict else None
    with session(mode, binary, args) as worker:
        start = time.perf_counter_ns()
        worker.start()
        startup = time.perf_counter_ns() - start
        pid = worker.proc.pid
        failed = False
        for request, (cycle, query) in enumerate(calls(tag["group"], args.runs)):
            row, body = worker.ask(texts[query].encode())
            row.update(tag, kind="query", cycle=cycle, query=query, request=request,
                       resident_bytes=resident, startup_ns=startup, **layout.process(pid))
            check_answer(row, body, answers[query])
            emit(row)
            failed |= row["status"] != "ok"
            if worker.proc is None or worker.proc.pid != pid:
                return False
    return not failed


def diagnose(args, release, group, arm, texts, answers, emit, *, sequence=None):
    """Replay two cycles separately. Preserve a checked trace for every individual request."""
    cmd = [release / "wdbench-ids", args.store, str(args.cache_mb), str(args.timeout),
           str(args.memory_mb), str(args.max_rows), str(args.max_bytes)]
    with tempfile.TemporaryFile() as trace, subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=trace, env=worker_env(args)
    ) as proc:
        try:
            with deadline(args.startup_timeout):
                ready = proc.stdout.readline(128).strip()
                require(ready == f"ready {TRIPLES}".encode(), "wrong diagnostic graph")
            start = os.fstat(trace.fileno()).st_size
            for cycle, query in (calls(group, 1) if sequence is None else sequence):
                with deadline(args.timeout + args.grace):
                    row, body = embedded(proc, texts[query].encode(), args.max_bytes)
                check_answer(row, body, answers[query])
                end = os.fstat(trace.fileno()).st_size
                messages = os.pread(trace.fileno(), end - start, start).decode().splitlines()
                start = end
                events = [line for line in messages if line.startswith("packed_")]
                emit(dict(kind="trace", group=group, arm=arm, cycle=cycle, query=query,
                          events=events, status=row["status"], typed=row.get("typed")))
                require(row["status"] == "ok", "diagnostic call failed")
            proc.stdin.close()
            require(proc.wait(timeout=args.grace) == 0, "diagnostic worker exit")
        finally:
            if proc.poll() is None:
                proc.kill()


def campaign(args, manifest, releases, stores, texts, answers, emit):
    failures = 0
    for ordinal, tag in enumerate(schedule()):
        require(boot_id() == manifest["boot"], "boot changed during timing")
        tag.update(ordinal=ordinal)
        if not ordinal % (2 * len(POLICIES)):
            print("measurement", ordinal, tag["mode"], tag["group"], flush=True)
        label = "main" if tag["arm"] == "main" else "candidate"
        args.store = stores["main" if label == "main" else "control"]
        try:
            with layout.controls("off", "off", args.work, POLICIES[tag["arm"]]):
                ok = measure(args, releases[label], tag, texts, answers, emit)
            failures += not ok
        except Exception as error:
            emit(dict(kind="error", exception=type(error).__name__, **tag))
            failures += 1

    args.store = stores["control"]
    for group, arm in diagnostics():
        require(boot_id() == manifest["boot"], "boot changed during diagnostics")
        try:
            with layout.controls("off", "off", args.work, {**POLICIES[arm], "TL_PACKED_TRACE": "1"}):
                diagnose(args, releases["candidate"], group, arm, texts, answers, emit)
        except Exception as error:
            emit(dict(kind="trace_error", group=group, arm=arm, exception=type(error).__name__))
            failures += 1
    return failures


def trial(args):
    args.output.mkdir()
    args.work.mkdir()
    args.expected_triples = TRIPLES
    packed_tail.prepare(args.work / "fixture", ITEMS, True)
    args.source = args.work / "fixture/input.nt"
    source, triples, texts, answers = catalog(ITEMS, True)
    require((sha256(args.source), source, triples) == (SOURCE, SOURCE, TRIPLES), "fixture mismatch")
    texts = {name: " ".join(text.splitlines()) for name, text in texts.items()}
    releases = {"main": args.main, "candidate": args.candidate}
    commits = {"main": args.main_sha, "candidate": args.candidate_sha}
    manifest = setup(releases, commits, texts)
    manifest.update(version="packed-coverage-v1", policies=POLICIES, builds=["main", "control"],
                    frame_windows=0, evict=args.evict, system=platform.system())
    (args.output / "setup.json").write_text(json.dumps(manifest, indent=2) + "\n")
    with (args.output / "samples.jsonl").open("x") as log:
        def emit(row):
            print(json.dumps(row, separators=(",", ":")), file=log, flush=True)

        ledger, stores = build_stores(args, manifest, releases, emit)
        failures = campaign(args, manifest, releases, stores, texts, answers, emit)
    for arm, path in stores.items():
        require(store_files(path, 4) == ledger[arm], "base changed during execution")
    require(boot_id() == manifest["boot"], "boot changed")
    require(sha256(args.source) == SOURCE and identities(releases) == manifest["binaries"],
            "input or executable changed")
    require(not failures, f"{failures} failures")
    checksums = {p.name: sha256(p) for p in args.output.iterdir()}
    (args.output / "complete.json").write_text(json.dumps(checksums, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("main", "candidate", "work", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("main_sha")
    parser.add_argument("candidate_sha")
    parser.add_argument("--no-evict", action="store_false", dest="evict", help="uncontrolled OS pages")
    parser.set_defaults(**LIMITS)
    trial(parser.parse_args())
