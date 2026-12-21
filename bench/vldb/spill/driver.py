"""Run only the registered spill diagnostics on a local, shared, read-only base.

Every query gets a fresh budget. Keep the private journal on any fault,
including a stop due to disk pressure or the shared-machine deadline.
"""
import argparse
import gzip
import json
import os
import signal
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

from . import receipt
from .selection import (
    CACHE_MIB, CAP, MAX_BYTES, QUERY_SECONDS, STORE, TRIPLES, WALL_SECONDS,
    cases, digest, eligible, encoded, environment, matrix, project_orders, require, signature,
)

# Reuse the corpus verifier and its whole-exchange alarm. Nothing
# from the Python verifier is included in the instrumented query clocks.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wdbench"))
from run import check_body
from worker import DeadlineExceeded, deadline


def labels(plan, source):
    """Rebuild siblings without reading any posting before a measured call."""
    inputs, excluded = eligible(cases(source, "full"))
    labels = plan["pairs"]["labels"]
    require(inputs.keys() | excluded.keys() == labels.keys() and
            all(labels[k] == v for k, v in excluded.items()), "changed pair registry")
    queries = {}
    for role, selected in plan["pairs"]["selected"].items():
        source_case, typed = inputs[selected["original"]]
        require(selected["answer"] == list(typed), "changed independent answer")
        for variant, expected in selected["variants"].items():
            siblings = [source_case.query] if variant == "original" else project_orders(source_case)
            matches = {text for text in siblings if digest(text) == expected}
            require(len(matches) == 1, "unknown derived sibling")
            text = matches.pop()
            require(b"\n" not in text and b"\r" not in text, "multiline query")
            queries[role, variant] = text, source_case.variables
    return queries


def launch(args, scratch, error):
    command = [args.binary, "--execute", args.store, scratch, str(CACHE_MIB),
               str(QUERY_SECONDS), str(CAP), str(MAX_BYTES)]
    return subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=error, env=environment())


def receive(proc, ticket, text, variables):
    _, _, mode, quota, policy, pressure = ticket
    message = f"{mode}\t{quota << 20}\t{policy}\t{pressure}\t".encode() + text + b"\n"
    with deadline(WALL_SECONDS):
        start = time.perf_counter_ns()
        proc.stdin.write(message)
        proc.stdin.flush()
        row = receipt.parse(proc.stdout.readline(4096))
        body = proc.stdout.read(row["size"])
        row["wall_ns"] = time.perf_counter_ns() - start
        require(len(body) == row["size"], "truncated answer")
    validation = check_body(body, variables, CAP, row["rows"]) if body else {"status": "no_body"}
    return dict(row, label=list(ticket), query_sha256=digest(text), opening=os.urandom(32).hex(),
                validation=validation["status"], typed=validation.get("typed"))


def version(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def identify(args, plan):
    revision = version("rev-parse", args.worker + "^{commit}")
    driver = version("rev-parse", "HEAD")
    version("diff", "--quiet", "HEAD")
    version("diff", "--quiet", revision, driver, "--", "Cargo.lock", "Cargo.toml",
            "crates", "src", "bench/vldb/wdbench")
    return dict(plan_sha256=signature(plan), binary_sha256=digest(args.binary.read_bytes()),
                revision=revision, driver=driver, store_sha256=digest((args.store / "MANIFEST").read_bytes()),
                started_ns=time.time_ns(), cache_mib=CACHE_MIB, host="shared",
                system=platform.system(), machine=platform.machine())


def reap(proc):
    """Own this PID's sole wait. Avoid process-family maxima or sampled RSS."""
    shutdown = time.perf_counter_ns()
    try:
        with deadline(2):
            try:
                proc.stdin.close()
            except BrokenPipeError:
                pass
            _, status, usage = os.wait4(proc.pid, 0)
    except DeadlineExceeded:
        # The child is not reaped until wait4, including a crashed
        # writer or a partial final frame that no consumer drained.
        try:
            os.kill(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        _, status, usage = os.wait4(proc.pid, 0)
    proc.returncode = os.waitstatus_to_exitcode(status)
    elapsed = time.perf_counter_ns() - shutdown
    proc.stdout.close()
    return dict(workers=1, shutdown_ns=elapsed, maxrss=usage.ru_maxrss,
                rss_unit=receipt.rss_unit(platform.system()),
                minflt=usage.ru_minflt, majflt=usage.ru_majflt)


def collect(args, plan, queries, journal):
    scratch = args.output / "scratch"
    scratch.mkdir()
    with (args.output / "stderr.log").open("xb") as log:
        metadata = identify(args, plan)
        history = dict(metadata=metadata, samples=[])
        def record(event):
            journal.write(encoded(event) + b"\n")
            journal.flush()
        record({"open": metadata})
        require(metadata["store_sha256"] == STORE, "wrong graph")
        require(shutil.disk_usage(scratch).free >= 15 << 30, "disk guard")
        require(args.stop - time.time() > 2 * WALL_SECONDS + 5, "insufficient lease")
        startup = None
        started = time.perf_counter_ns()
        proc = launch(args, scratch, log)
        status = "startup"
        try:
            with deadline(WALL_SECONDS):
                require(proc.stdout.readline(128) == f"ready {TRIPLES}\n".encode(), "worker start")
            startup = time.perf_counter_ns() - started
            status = "complete"
            tickets = matrix()
            for i, label in enumerate(tickets):
                if args.stop - time.time() < WALL_SECONDS + 5:
                    status = "lease"
                    break
                if shutil.disk_usage(scratch).free < 15 << 30:
                    status = "disk_guard"
                    break
                record({"index": i, "start": label})
                row = receive(proc, label, *queries[label[:2]])
                record({"index": i, "result": row})
                history["samples"].append(row)
                if any(scratch.iterdir()):
                    status = "scratch_not_empty"
                    break
                if i % 32 == 0:
                    print(f"captured {i+1} / {len(tickets)}", flush=True)
        except DeadlineExceeded:
            status = "worker_deadline"
        except (OSError, ValueError, EOFError):
            status = "framing_error"
        finally:
            process = reap(proc)
            process.update(startup_ns=startup, session_ns=time.perf_counter_ns()-started)
            history["process"] = process
            history["close"] = dict(status=status, exit=proc.returncode,
                                    store_sha256=digest((args.store / "MANIFEST").read_bytes()))
            record({"close": history["close"], "process": process})
    return history


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--worker", required=True, help="git revision of the built worker")
    parser.add_argument("--stop", required=True, type=int, help="absolute UTC stop in epoch seconds")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_bytes())
    receipt.check_plan(plan)
    queries = labels(plan, args.source)
    args.output.mkdir(mode=0o700)
    with (args.output / "private.jsonl").open("xb") as journal:
        history = collect(args, plan, queries, journal)
    data = gzip.compress(encoded(history), compresslevel=9, mtime=0)
    (args.output / "private.json.gz").write_bytes(data)
    print(f"received {len(history['samples'])} attempts, {history['close']['status']}", flush=True)
    receipt.check(plan, history)


if __name__ == "__main__":
    main()
