"""One exclusive, serial macOS session. No process starts during assignment or replay."""

import argparse
from base64 import b64encode
import os
from pathlib import Path
import signal
import socket
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence
import pins
import protocol as p
sys.path.insert(0, str(p.HERE/"driver"))
import worker


class LaunchGuard:
    """Check the actual Python subprocess event before any enrolled worker runs."""
    active = None

    def __call__(self, event, args):
        if event != "subprocess.Popen" or self.active is None:
            return
        w, receipt, job = self.active
        exe, argv, cwd, env = args
        expected = p.expected_launch(job, w.binary, w.args.store, w.scratch, getattr(w, "port", None))
        p.check("launch" not in receipt and exe == w.binary and cwd is None
                and argv == expected["argv"] and env == expected["env"], "worker launch mismatch")
        receipt["launch"] = expected


class Session(worker.Worker):
    """Retain the worker startup proof. Stock transport, timeouts and response limits are unchanged."""
    def await_ready(self):
        with worker.deadline(self.args.startup_timeout):
            if self.mode == "http":
                while self.proc.poll() is None:
                    try:
                        with socket.create_connection(("127.0.0.1", self.port), timeout=1):
                            break
                    except OSError:
                        time.sleep(.05)
                else:
                    raise RuntimeError("server startup")
                header, data = worker.post(self.port, b"SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }",
                                           4096, self.wall_limit)
                self.proof = data or b""
                p.check(header["status"] == "ok", "startup request")
                worker.check_count(data, self.args.expected_triples)
            else:
                self.proof = self.proc.stdout.readline(128)
                p.check(self.proof == f"ready {self.args.expected_triples}\n".encode(), "startup count")
            p.check(self.proc.poll() is None, "startup exit")

    def finish(self, rec):
        proc = self.proc
        if proc is None:
            return
        try:
            with worker.deadline(5):
                p.check(proc.poll() is None, "premature exit")
                if self.mode == "http":
                    os.kill(proc.pid, signal.SIGTERM)
                else:
                    proc.stdin.close()
                    p.check(proc.stdout.read(1) == b"", "trailing native data")
                pid, status, stats = os.wait4(proc.pid, 0)
                proc.returncode = os.waitstatus_to_exitcode(status)
                p.check(pid == proc.pid, "wrong child")
                rec.update(exit=proc.returncode, rss=stats.ru_maxrss,
                           user_us=round(stats.ru_utime*1e6), kernel_us=round(stats.ru_stime*1e6))
        finally:
            self.stop()
            rec["exit"] = proc.returncode


def arm(root, reg, job, guard):
    directory = evidence.folder(root, job)
    directory.mkdir()
    temporary = directory/"scratch"
    temporary.mkdir()
    program = pins.program(reg, job)
    p.check(pins.stamp(Path(program["path"])) == program["stamp"], "changed executable")
    w = Session(job["mode"], program["path"], p.options(job, reg["base"]), str(temporary))
    packet = [(case, p.query(case)) for case in job["cases"]]
    receipt = dict(slot=job["slot"], load_before=os.getloadavg(), ready_end=0, calls=[])
    stderr = directory/"stderr"
    with stderr.open("xb", buffering=0) as log:
        def offset():
            return os.fstat(log.fileno()).st_size

        receipt["start"] = time.monotonic_ns()
        try:
            guard.active = (w, receipt, job)
            try:
                w.start(environment=p.BASE_ENV.copy(), stderr=log)
            finally:
                guard.active = None
                receipt["ready"] = b64encode(getattr(w, "proof", b"")).decode()
                receipt["ready_end"] = offset()
                receipt["ready_ns"] = time.monotonic_ns()
            p.check(receipt["launch"]["argv"] == w.proc.args and w.starts == 1, "startup roster")
            for name, data in packet:
                begin = time.monotonic_ns()
                r, body = w.ask(data)
                end = time.monotonic_ns()
                receipt["calls"].append(dict(case=name, begin=begin, end=end, stderr_end=offset(),
                                             sent=p.sha(data), result=r,
                                             body=b64encode(body or b"").decode("ascii")))
                if r.get("aborted") or w.proc is None:
                    break
        except Exception as exc:
            receipt.update(exception=type(exc).__name__)
        finally:
            try:
                w.finish(receipt)
            except Exception as exc:
                receipt["exception"] = receipt.get("exception", "")+" teardown "+type(exc).__name__
            receipt.update(end=time.monotonic_ns(), load_after=os.getloadavg())
    log = stderr.read_bytes()
    receipt["log_sha"] = p.sha(log)
    fingerprint = p.save(directory/"worker.json", receipt)
    verdict = evidence.inspect(reg, job, receipt, log)
    return fingerprint, verdict


def freeze(args):
    root = args.root.resolve()
    reg = pins.plan(root, args.scratch.resolve(strict=True), args.kit,
                    dict(stock=args.stock, candidate=args.candidate))
    pins.verify(reg)
    root.mkdir(mode=0o700)
    print(p.save(root/"plan.json", reg))


def acquire(args):
    p.check(args.exclusive, "exclusive run declaration required")
    root = args.root.resolve(strict=True)
    reg = p.read(root/"plan.json", args.pin)
    (root/"workers").mkdir()
    try:
        pins.recheck(root, reg)
    except Exception as exc:
        p.save(root/"preflight-failure.json", dict(reg=args.pin, utc=time.time_ns(),
                                                 error=type(exc).__name__, reason=str(exc)))
        raise
    t0 = time.monotonic_ns()
    start = p.save(root/"begin.json", dict(reg=args.pin, tick=t0, utc=time.time_ns(),
                                           exclusive=True, boot=reg["host"]["boot"]))
    guard = LaunchGuard()
    sys.addaudithook(guard)
    success, reason, roster = True, "", []
    with (root/"index.jsonl").open("xb", buffering=0) as ledger:
        for job in reg["jobs"]:
            entry = dict(slot=job["slot"])
            if not reason and job["slot"] == 12 and (not success or evidence.coherence(roster)):
                reason = "diagnostic screen"
            if not reason and time.monotonic_ns()-t0 > (pins.BUDGET-120)*10**9:
                reason = "session limit"
            if reason:
                entry.update(blocked=reason)
                success = False
            else:
                fingerprint, grade = arm(root, reg, job, guard)
                roster.append((job, grade))
                success &= not grade["errors"]
                entry.update(receipt=fingerprint, errors=grade["errors"])
            ledger.write(p.wire(entry))
            os.fsync(ledger.fileno())
            print(job["slot"], job["phase"], job["mode"], job["arm"],
                  reason or entry.get("errors") or "ok", flush=True)
    drift = None
    try:
        pins.recheck(root, reg)
    except Exception as exc:
        drift = dict(error=type(exc).__name__, reason=str(exc))
        success = False
    t1 = time.monotonic_ns()
    seal = p.save(root/"close.json", dict(reg=args.pin, begin=start, tick=t1, utc=time.time_ns(),
                                         boot=reg["host"]["boot"] if not drift else None,
                                         drift=drift, ledger=p.file_hash(root/"index.jsonl")))
    print("close SHA-256", seal, flush=True)
    if not success or evidence.coherence(roster) or t1-t0 > pins.BUDGET*10**9:
        raise SystemExit(2)


if __name__ == "__main__":
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__)
    cmds = ap.add_subparsers(required=True)
    f = cmds.add_parser("freeze")
    f.set_defaults(action=freeze)
    f.add_argument("root", type=Path)
    f.add_argument("--scratch", type=Path, required=True)
    for option in ("kit", "stock", "candidate"):
        f.add_argument("--"+option, required=True)
    r = cmds.add_parser("acquire")
    r.set_defaults(action=acquire)
    r.add_argument("root", type=Path)
    r.add_argument("--pin", required=True)
    r.add_argument("--exclusive", action="store_true")
    opts = ap.parse_args()
    opts.action(opts)
