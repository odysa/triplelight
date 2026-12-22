"""Run private component diagnostics without modifying the production worker.

Each attempted exchange gets a journal event. Stop after a failed launch,
and restart only for subsequent tickets on a failed query exchange.
"""

import argparse
import gzip
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import tempfile
import time

from component_plan import (
    ALARM,
    BYTES,
    CAP,
    RESULTS,
    STARTUP,
    STORE,
    TRIPLES,
    digest,
    encoded,
    fixtures,
    inputs,
    registration,
    require,
    stamp,
    tickets,
)
from run import check_body
from worker import DeadlineExceeded, deadline

METRICS = (
    "vertices frontier work lookups closure leading spoke counts probes initialization "
    "admitted reserved peak unwound refusals refused materialized materialized_bytes "
    "flat flat_bytes spill live aborted_spill cleanup saturated"
).split()
FREE = 15 << 30


def header(raw, metrics=METRICS):
    fields = raw.decode("ascii").split()
    require(raw.endswith(b"\n") and len(fields) == 4 + len(metrics), "malformed frame")
    code, count, length, decision, *values = fields
    for token in (count, length, *values):
        require(token.isdigit() and len(token) <= 20 and int(token) < 2**64, "counter outside u64")
    size = int(length)
    require(size <= BYTES and ((code == "ok") == (size != 0)), "invalid body length")
    return dict(
        status=code,
        rows=int(count),
        size=size,
        decision=decision,
        metrics=dict(zip(metrics, map(int, values), strict=True)),
    )


def exchange(proc, mode, arm, text, names):
    require(b"\n" not in text and b"\r" not in text, "invalid query frame")
    with deadline(ALARM):
        proc.stdin.write(f"{mode}\t{arm}\t".encode() + text + b"\n")
        proc.stdin.flush()
        row = header(proc.stdout.readline(4096))
        body = proc.stdout.read(row["size"])
        require(len(body) == row["size"], "truncated body")
        verdict = check_body(body, names, CAP, row["rows"]) if body else {"status": "no_body"}
        return dict(row, validation=verdict["status"], typed=verdict.get("typed"))


def environment():
    keep = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_", "WDBENCH"))}
    return dict(keep, RAYON_NUM_THREADS="1", RUST_BACKTRACE="0")


def kill(proc):
    try:
        os.kill(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def reap(proc, abort):
    if abort:
        kill(proc)
    try:
        with deadline(2):
            try:
                proc.stdin.close()
            except BrokenPipeError:
                pass
            _, code, usage = os.wait4(proc.pid, 0)
    except DeadlineExceeded:
        kill(proc)
        _, code, usage = os.wait4(proc.pid, 0)
    proc.returncode = os.waitstatus_to_exitcode(code)
    proc.stdout.close()
    return dict(
        exit=proc.returncode,
        abort=abort,
        rss=usage.ru_maxrss,
        faults_minor=usage.ru_minflt,
        faults_major=usage.ru_majflt,
    )


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def metadata(args, plan):
    source = git("rev-parse", args.worker + "^{commit}")
    require(not git("status", "--porcelain"), "dirty worktree")
    runner = git("rev-parse", "HEAD")
    git(
        "diff",
        "--quiet",
        source,
        runner,
        "--",
        "crates",
        "src",
        "Cargo.lock",
        "Cargo.toml",
        "bench/vldb/wdbench/src",
        "bench/vldb/wdbench/Cargo.lock",
        "bench/vldb/wdbench/Cargo.toml",
    )
    system = platform.system()
    return dict(
        worker=source,
        runner=runner,
        binary=digest(args.binary.read_bytes()),
        plan=stamp(plan),
        machine=platform.machine(),
        system=system,
        host="shared",
        rss_unit={"Darwin": "bytes", "Linux": "KiB"}.get(system, "platform-native"),
    )


def panel(source):
    if source:
        for ticket in tickets(len(source), 1):
            case, cohort, _ = source[ticket[1]]
            yield ticket, cohort, case.query, case.variables
    else:
        controls = list(fixtures())
        for ticket in tickets(len(controls), 2):
            f = controls[ticket[1]]
            yield ticket, f.label, f.text(), {"x", "leaf", "z"}


def collect(args, source, meta):
    args.output.mkdir(mode=0o700)
    journal = (args.output / "events.jsonl").open("xb", buffering=0)
    errors = (args.output / "stderr.log").open("xb", buffering=0)
    proc = None
    children = []
    samples = []
    current = None
    banned = None
    active = None

    def event(kind, value):
        journal.write(encoded(dict(kind=kind, value=value)) + b"\n")

    def close(abort=False):
        nonlocal proc
        if proc is not None:
            receipt = dict(active, **reap(proc, abort))
            children.append(receipt)
            event("exit", receipt)
            proc = None

    def room():
        if shutil.disk_usage(args.output).free < FREE:
            return "disk_guard"
        if args.stop and time.time() + ALARM + 3 + (STARTUP if proc is None else 0) >= args.stop:
            return "deadline_guard"
        return None

    try:
        event("start", meta)
        with tempfile.TemporaryDirectory(dir=args.output) as folder:
            fixture = Path(folder) / "synthetic.nt"
            for ticket, cohort, text, names in panel(source):
                rep, i, mode, arm = ticket
                identity = dict(ticket=list(ticket), cohort=cohort, query=digest(text))
                if not source and current != i:
                    close()
                    current = i
                banned = banned or room()
                if banned:
                    sample = dict(status=banned)
                else:
                    event("request", identity)
                    try:
                        if proc is None:
                            if source:
                                method, base, expected = "component-v1", args.store, TRIPLES
                            else:
                                graph = list(fixtures())[i].graph()
                                fixture.write_bytes(graph)
                                method, base, expected = "component-fixture-v1", fixture, graph.count(b"\n")
                            active = dict(worker=len(children), first=list(ticket), ready=False)
                            proc = subprocess.Popen(
                                [args.binary, method, base],
                                stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE,
                                stderr=errors,
                                env=environment(),
                            )
                            with deadline(STARTUP):
                                require(
                                    proc.stdout.readline(256) == f"ready {expected}\n".encode(),
                                    "wrong startup or triple count",
                                )
                            active["ready"] = True
                            event("ready", active)
                        sample = exchange(proc, mode, arm, text, names)
                    except (DeadlineExceeded, OSError, ValueError, UnicodeError) as err:
                        if not proc or not active["ready"]:
                            sample = dict(status="startup_error")
                            banned = "after_startup_error"
                        else:
                            sample = dict(
                                status="client_timeout"
                                if isinstance(err, DeadlineExceeded)
                                else "protocol_error"
                            )
                        close(abort=True)
                row = dict(identity, **sample, opening=os.urandom(32).hex())
                event("sample", row)
                samples.append(row)
            close()
    finally:
        close(abort=True)
        if source:
            meta["store_after"] = digest((args.store / "MANIFEST").read_bytes())
        event("closed", meta)
        journal.close()
        errors.close()
    data = dict(metadata=meta, processes=children, samples=samples)
    with (args.output / "private.json.gz").open("xb") as f:
        f.write(gzip.compress(encoded(data), mtime=0))
    if source:
        require(meta["store_after"] == STORE, "store changed during execution")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--worker", required=True)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--keys", type=Path)
    parser.add_argument("--stop", type=float, help="latest allowed Unix timestamp")
    args = parser.parse_args()
    require(bool(args.store) == bool(args.keys) == bool(args.source), "incomplete source arguments")
    if args.store:
        require(args.stop and time.time() + STARTUP + ALARM + 3 < args.stop, "insufficient time")
    require(shutil.disk_usage(args.output.parent).free >= FREE, "insufficient space")
    plan = json.loads((RESULTS / "plan.json").read_bytes())
    require(plan == registration(), "registration changed")
    cohort = inputs(args.source, args.keys) if args.source else None
    meta = metadata(args, plan)
    if cohort:
        meta["store_before"] = digest((args.store / "MANIFEST").read_bytes())
        require(meta["store_before"] == STORE, "wrong store")
    os.umask(0o077)
    data = collect(args, cohort, meta)
    print(len(data["samples"]), "tickets", len(data["processes"]), "processes")
    if cohort:
        print("store closed and manifest verified")


if __name__ == "__main__":
    main()
