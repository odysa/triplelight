"""One exclusive, serial macOS session. No process starts during assignment or replay."""

import argparse
from base64 import b64encode
import os
from pathlib import Path
import subprocess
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
    def start(self, *, environment, stderr):
        p.check(self.starts == 0 and self.proc is None, "retry forbidden")
        pins.clean(environment)
        p.check(environment == p.BASE_ENV, "noncanonical starting environment")
        env = worker.worker_env(self.args, environment)
        env.update(TRIPLELIGHT_HOST="127.0.0.1", TRIPLELIGHT_SCRATCH_DIR=self.scratch)
        if self.args.trace:
            env.update(TRIPLELIGHT_TRACE_MERGE_SIP="1", TRIPLELIGHT_TRACE_BLOCK_CACHE="1")
        self.starts += 1
        self.proc = subprocess.Popen(self.pipe_command(), stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=stderr, env=env)
        with worker.deadline(self.args.startup_timeout):
            self.proof = self.proc.stdout.readline(128)
            expected = f"ready {self.args.expected_triples} sipcross454-v1\n".encode()
            p.check(self.proof == expected and self.proc.poll() is None, "startup proof")

    def finish(self, rec):
        proc = self.proc
        if proc is None:
            return
        try:
            with worker.deadline(5):
                p.check(proc.poll() is None, "premature exit")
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
    w = Session(job["mode"], program["path"], p.options(job, reg["base"]), str(temporary))
    packet = [(item, p.frame(item)) for item in job["turns"]]
    receipt = dict(slot=job["slot"], load_before=os.getloadavg(), ready_end=0, calls=[])
    stderr = directory/"stderr"
    with stderr.open("xb", buffering=0) as log:
        def offset():
            return os.fstat(log.fileno()).st_size

        receipt["start"] = time.monotonic_ns()
        try:
            guard.active = (w, receipt, job)
            try:
                p.check(pins.stamp(Path(program["path"])) == program["stamp"], "changed executable")
                w.start(environment=p.BASE_ENV.copy(), stderr=log)
            finally:
                guard.active = None
                receipt["ready"] = b64encode(getattr(w, "proof", b"")).decode()
                receipt["ready_end"] = offset()
                receipt["ready_ns"] = time.monotonic_ns()
            p.check(receipt["launch"]["argv"] == w.proc.args and w.starts == 1, "startup roster")
            for item, data in packet:
                begin = time.monotonic_ns()
                r, body = w.ask(data)
                end = time.monotonic_ns()
                receipt["calls"].append(dict(**item, begin=begin, end=end, stderr_end=offset(),
                                             sent=p.sha(data), result=r,
                                             body=b64encode(body or b"").decode("ascii")))
                if r.get("status") != "ok" or r.get("aborted") or w.proc is None:
                    break
        except Exception as exc:
            receipt.update(exception=type(exc).__name__)
        finally:
            try:
                w.finish(receipt)
            except Exception as exc:
                receipt["exception"] = receipt.get("exception", "")+" teardown "+type(exc).__name__
            receipt.update(end=time.monotonic_ns(), load_after=os.getloadavg())
    if any(temporary.iterdir()):
        receipt["exception"] = receipt.get("exception", "") + " residual scratch"
    log = stderr.read_bytes()
    receipt["log_sha"] = p.sha(log)
    fingerprint = p.save(directory/"worker.json", receipt)
    verdict = evidence.inspect(reg, job, receipt, log)
    return fingerprint, verdict, len(log)+(directory/"worker.json").stat().st_size


def freeze(args):
    root = args.root.resolve()
    reg = pins.plan(root, args.build.resolve(strict=True), args.kit, args.forecast)
    pins.verify(reg)
    root.mkdir(mode=0o700)
    print(p.save(root/"plan.json", reg))


def acquire(args):
    p.check(args.exclusive, "exclusive run declaration required")
    root = args.root.resolve(strict=True)
    reg = p.read(root/"plan.json", args.pin)
    p.check(str(root) == reg["root"], "attempt path")
    (root/"workers").mkdir()
    try:
        pins.recheck(root, reg)
    except Exception as exc:
        p.save(root/"preflight-failure.json", dict(reg=args.pin, utc=time.time_ns(),
                                                 error=type(exc).__name__, reason=str(exc)))
        raise
    t0, utc0 = time.monotonic_ns(), time.time_ns()
    start = p.save(root/"begin.json", dict(reg=args.pin, tick=t0, utc=utc0,
                                           exclusive=True, boot=reg["host"]["boot"]))
    guard = LaunchGuard()
    sys.addaudithook(guard)
    success, reason, roster, size = True, "", [], 0
    with (root/"index.jsonl").open("xb", buffering=0) as ledger:
        for job in reg["jobs"]:
            entry = dict(slot=job["slot"])
            if not reason and (not success or evidence.coherence(roster)):
                reason = "worker failure"
            if not reason and size > pins.RAW_LIMIT:
                reason = "raw limit"
            if not reason and not pins.in_session(time.monotonic_ns()-t0, time.time_ns()-utc0, pins.RESERVE):
                reason = "session limit"
            if reason:
                entry.update(blocked=reason)
                success = False
            else:
                fingerprint, grade, nbytes = arm(root, reg, job, guard)
                size += nbytes
                roster.append((job, grade))
                success &= not grade["errors"]
                entry.update(receipt=fingerprint, errors=grade["errors"])
            ledger.write(p.wire(entry))
            os.fsync(ledger.fileno())
            print(job["slot"], job["phase"], job["cache_mb"], job["panel"], job["arm"],
                  reason or entry.get("errors") or "ok", flush=True)
    drift = None
    try:
        pins.recheck(root, reg)
    except Exception as exc:
        drift = dict(error=type(exc).__name__, reason=str(exc))
        success = False
    t1, utc1 = time.monotonic_ns(), time.time_ns()
    seal = p.save(root/"close.json", dict(reg=args.pin, begin=start, tick=t1, utc=utc1,
                                         boot=reg["host"]["boot"] if not drift else None,
                                         raw_bytes=size, drift=drift, ledger=p.file_hash(root/"index.jsonl")))
    print("close SHA-256", seal, flush=True)
    if (not success or size > pins.RAW_LIMIT or evidence.coherence(roster)
            or utc1 <= utc0 or not pins.in_session(t1-t0, utc1-utc0)):
        raise SystemExit(2)


if __name__ == "__main__":
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cmds = ap.add_subparsers(required=True)
    f = cmds.add_parser("freeze", allow_abbrev=False)
    f.set_defaults(action=freeze)
    f.add_argument("root", type=Path)
    f.add_argument("--build", type=Path, required=True)
    f.add_argument("--kit", required=True)
    f.add_argument("--forecast", action="append", default=[], metavar="SHA256",
                   help="precommitted external forecast digest, repeat once per independent file")
    r = cmds.add_parser("acquire", allow_abbrev=False)
    r.set_defaults(action=acquire)
    r.add_argument("root", type=Path)
    r.add_argument("--pin", required=True)
    r.add_argument("--exclusive", action="store_true")
    opts = ap.parse_args()
    opts.action(opts)
