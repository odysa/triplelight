"""Capture one private chain trial. No raw query or term is published."""

import argparse
from contextlib import contextmanager
import gzip
import os
from pathlib import Path
import platform
import shutil
import subprocess
import threading
import time

from chain_plan import CHECK_INTERVAL, SPACE, open_panel, schedule
from component_driver import METRICS, environment, header, kill, metadata, reap
from component_plan import ALARM, CAP, STARTUP, STORE, TRIPLES, digest, encoded, require
from run import check_body
from worker import DeadlineExceeded, deadline

FIELDS = "work lookups seeds seeks probes initialization arrivals reductions transfers staged".split() + METRICS[10:]


def pressure(root, stop, margin=0):
    if stop is not None and time.time() + margin >= stop:
        return "deadline_guard"
    if shutil.disk_usage(root).free < SPACE:
        return "disk_guard"
    if platform.system() == "Darwin":
        state = subprocess.check_output(["sysctl", "-n", "kern.memorystatus_vm_pressure_level"], timeout=2)
        if state.strip() != b"1":
            return "memory_guard"
    elif platform.system() == "Linux":
        items = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
        if int(items["MemAvailable"].split()[0]) < 3 << 20:
            return "memory_guard"
    elif stop is not None:
        return "unknown_host"
    return None


class Guard:
    """Terminate the owned worker on pressure. Never restart after a guard."""

    def __init__(self, root, stop):
        self.root = root
        self.stop = stop
        self.latched = None
        self.checks = 0

    def check(self, margin=0):
        if not self.latched:
            try:
                self.checks += 1
                self.latched = pressure(self.root, self.stop, margin)
            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                self.latched = "monitor_error"
        return self.latched

    @contextmanager
    def watch(self, proc):
        done = threading.Event()

        def monitor():
            while not done.wait(CHECK_INTERVAL):
                if self.check():
                    kill(proc)
                    break

        watcher = threading.Thread(target=monitor, daemon=True)
        watcher.start()
        try:
            yield
        finally:
            done.set()
            watcher.join()


def exchange(proc, ticket, job, path):
    cap, delivery, _, arm = ticket
    require(b"\n" not in job.text and b"\r" not in job.text, "malformed query frame")
    with deadline(ALARM):
        proc.stdin.write(f"{delivery}\t{cap}/{arm}\t".encode() + job.text + b"\n")
        proc.stdin.flush()
        line = proc.stdout.readline(4096)
        with path.with_suffix(".frame").open("xb") as out:
            out.write(line)
        row = header(line, FIELDS)
        body = proc.stdout.read(row["size"])
        if body:
            with path.open("xb") as out:
                out.write(body)
        require(len(body) == row["size"], "incomplete answer")
        value = check_body(body, job.variables, CAP, row["rows"]) if body else {"status": "no_body"}
        return dict(row, frame=digest(line), body=digest(body), validation=value["status"], typed=value.get("typed"))


def capture(opts, jobs, db, meta):
    out = opts.output
    out.mkdir(mode=0o700)
    guard = Guard(out, opts.stop)
    if db is None:
        method, graph, count = "chain-v1", opts.store, TRIPLES
    else:
        method, graph, count = "chain-fixture-v1", out / "fixture.nt", db.count(b"\n")
        graph.write_bytes(db)
    samples, children = [], []
    proc = active = None
    events = (out / "events.jsonl").open("xb", buffering=0)
    errors = (out / "stderr.log").open("xb", buffering=0)

    def event(kind, value):
        events.write(encoded(dict(kind=kind, value=value)) + b"\n")

    def close(abort=False):
        nonlocal proc
        if proc is not None:
            receipt = dict(active, **reap(proc, abort))
            children.append(receipt)
            event("exit", receipt)
            proc = None

    def issue(n, ticket, job):
        nonlocal proc, active
        if proc is not None and active["group"] != list(ticket[:2]):
            close()
        if guard.check(ALARM + 3 + (STARTUP if proc is None else 0)):
            return dict(status=guard.latched)
        try:
            if proc is None:
                active = dict(group=list(ticket[:2]), first=n, ready=False)
                proc = subprocess.Popen([opts.binary, method, graph], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=errors, env=environment())
                with guard.watch(proc), deadline(STARTUP):
                    require(proc.stdout.readline(256) == f"ready {count}\n".encode(), "startup mismatch")
                    active["ready"] = True
                    event("ready", active)
            if guard.latched:
                close(True)
                return dict(status=guard.latched)
            with guard.watch(proc):
                sample = exchange(proc, ticket, job, out / f"{n:03d}.body")
            if guard.latched:
                close(True)
                sample["guard_after_frame"] = guard.latched
            return sample
        except (DeadlineExceeded, OSError, ValueError, UnicodeError) as err:
            if guard.latched:
                status = guard.latched
            elif not active["ready"]:
                status = "startup_error"
                guard.latched = "after_startup_error"
            else:
                status = "client_timeout" if isinstance(err, DeadlineExceeded) else "protocol_error"
            close(True)
            return dict(status=status, failure=type(err).__name__)

    try:
        event("start", meta)
        for n, ticket in enumerate(schedule()):
            item = jobs[ticket[2]]
            identity = dict(ticket=list(ticket), query=digest(item.text), group=item.cohort)
            event("assignment", identity)
            response = issue(n, ticket, item)
            row = dict(identity, **response, opening=os.urandom(32).hex())
            samples.append(row)
            event("sample", row)
        close()
    finally:
        close(True)
        if db is None:
            meta["store_after"] = digest((graph / "MANIFEST").read_bytes())
        meta.update(pressure_checks=guard.checks, latched=guard.latched)
        event("closed", meta)
        events.close()
        errors.close()
    data = dict(metadata=meta, processes=children, samples=samples)
    with (out / "private.json.gz").open("xb") as f:
        f.write(gzip.compress(encoded(data), mtime=0))
    require(db is not None or meta["store_after"] == STORE, "store changed")
    return data


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("binary", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--worker", required=True)
    cli.add_argument("--source", type=Path)
    cli.add_argument("--keys", type=Path)
    cli.add_argument("--store", type=Path)
    cli.add_argument("--stop", type=float)
    opts = cli.parse_args()
    require(bool(opts.source) == bool(opts.keys) == bool(opts.store) == bool(opts.stop), "incomplete real inputs")
    os.umask(0o077)
    plan, jobs, db = open_panel(opts.source, opts.keys)
    meta = metadata(opts, plan)
    require(not pressure(opts.output.parent, opts.stop, STARTUP + ALARM + 3), "host guard")
    if db is None:
        meta["store_before"] = digest((opts.store / "MANIFEST").read_bytes())
        require(meta["store_before"] == STORE, "wrong store")
    data = capture(opts, jobs, db, meta)
    print(len(data["samples"]), "assignments", len(data["processes"]), "processes")
    require(meta["latched"] is None, "guard stopped the capture")
    print("all workers closed")


if __name__ == "__main__":
    main()
