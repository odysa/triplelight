"""One registered panel per exclusive serial session. No process starts during import."""

import argparse
import fcntl
from base64 import b64encode
import os
from pathlib import Path
import resource
import shutil
import signal
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence
import pins
import protocol as p
sys.path.insert(0, str(p.HERE/"driver"))
import worker


class LaunchGuard:
    """Independently check the actual subprocess event while dispatching a worker."""
    active = None

    def __call__(self, event, args):
        if event != "subprocess.Popen" or self.active is None:
            return
        reg, job, w, receipt = self.active
        exe, argv, cwd, env = args
        expected = p.expected_launch(reg, job, pins.program(reg, job)["path"], w.scratch,
                                     getattr(w, "port", None))
        p.check("launch" not in receipt and exe == expected["argv"][0] and cwd is None
                and argv == expected["argv"] and env == expected["env"], "unexpected launch")
        receipt["launch"] = expected


class Session(worker.Worker):
    """Retain startup proof. Use the stock query clocks, caps and transport."""

    def await_ready(self):
        with worker.deadline(self.args.startup_timeout):
            if self.mode == "http":
                marker = f"serving SPARQL at http://127.0.0.1:{self.port}/sparql\n".encode()
                while self.proc.poll() is None:
                    # Only probe a listener announced by this process.
                    with self.log_path.open("rb") as f:
                        if f.read(1024).endswith(marker):
                            break
                    time.sleep(.02)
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
                rec.update(rss=stats.ru_maxrss, user_us=round(stats.ru_utime*1e6),
                           kernel_us=round(stats.ru_stime*1e6))
        finally:
            self.stop()
            rec["exit"] = proc.returncode


def start(w, reg, job, guard, record, log):
    previous = resource.getrlimit(resource.RLIMIT_FSIZE)
    cap = pins.DISK["file_bytes"]
    p.check(previous[0] == resource.RLIM_INFINITY or previous[0] >= cap, "file limit too small")
    try:
        resource.setrlimit(resource.RLIMIT_FSIZE, (cap, previous[1]))
        guard.active = reg, job, w, record
        w.start(environment=p.environment(reg, job), stderr=log)
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, previous)
        record.update(ready=b64encode(getattr(w, "proof", b"")).decode(), starts=w.starts,
                      ready_end=os.fstat(log.fileno()).st_size, ready_ns=time.monotonic_ns())
    p.check(record["launch"]["argv"] == w.proc.args and w.starts == 1, "startup roster")


def arm(root, reg, job, guard):
    directory = evidence.folder(root, job)
    directory.mkdir()
    scratch = directory/"scratch"
    scratch.mkdir()
    program = pins.program(reg, job)
    w = Session(job["mode"], program["path"], p.options(reg["base"]), str(scratch))
    data = p.query(job["case"])
    w.log_path = directory/"stderr"
    rec = dict(slot=job["slot"], exe=program["sha"], load_before=os.getloadavg(),
               ready_end=0, ready_ns=0, calls=[])
    with w.log_path.open("xb", buffering=0) as log:
        rec["start"] = time.monotonic_ns()
        try:
            start(w, reg, job, guard, rec, log)
            for _ in range(2):
                p.check(w.proc is not None and w.proc.poll() is None, "worker exited between calls")
                begin = time.monotonic_ns()
                status, body = w.ask(data)
                end = time.monotonic_ns()
                rec["calls"].append(dict(case=job["case"], begin=begin, end=end,
                                         stderr_end=os.fstat(log.fileno()).st_size, sent=p.sha(data),
                                         result=status, body=b64encode(body or b"").decode()))
                if status.get("aborted") or w.proc is None:
                    break
        except Exception as exc:
            rec["exception"] = type(exc).__name__ + " " + str(exc)[:300]
        finally:
            try:
                w.finish(rec)
            except Exception as exc:
                rec["exception"] = rec.get("exception", "")+" teardown "+type(exc).__name__
            guard.active = None
            rec.update(end=time.monotonic_ns(), load_after=os.getloadavg(),
                       scratch_empty=not any(scratch.iterdir()))
    raw = w.log_path.read_bytes()
    rec["log_sha"] = p.sha(raw)
    path = directory/"worker.json"
    token = p.save(path, rec)
    verdict = evidence.inspect(reg, job, rec, raw)
    return dict(slot=job["slot"], receipt=token, errors=verdict["errors"],
                bytes=path.stat().st_size + len(raw)), rec["scratch_empty"]


def freeze(args):
    root = args.root.resolve()

    def spec(release, manifest, pin):
        return dict(release=str(release.resolve(strict=True)),
                    manifest=str(manifest.resolve(strict=True)), pin=pin)

    specs = dict(candidate=spec(args.candidate, args.build_manifest, args.build_pin))
    stock = (args.stock, args.stock_manifest, args.stock_pin)
    if any(stock):
        p.check(all(stock), "stock requires release, manifest and digest")
        specs["stock"] = spec(*stock)
    reg = pins.plan(root, args.base.resolve(strict=True), args.kit, args.panel, args.blocks, specs)
    pins.verify(reg)
    root.mkdir(mode=0o700)
    print(p.save(root/"plan.json", reg))


def admission(root, reg, job, begin, charged):
    # Leave room for one capped child log, bounded bodies and controller metadata.
    if time.monotonic_ns() - begin > (pins.BUDGET-120)*10**9:
        return "session limit"
    if (charged + (5 << 20) > pins.DISK["session_bytes"]
            or shutil.disk_usage(root).free < pins.DISK["min_free"]):
        return "disk limit"
    exe = pins.program(reg, job)
    path = Path(exe["path"])
    if path.is_symlink() or not path.is_file() or pins.stamp(path) != exe["stamp"]:
        return "executable drift"
    return ""


def dispatch(root, reg, begin):
    guard = LaunchGuard()
    sys.addaudithook(guard)
    failed, stop, charged = False, "", 8 << 20
    with (root/"index.jsonl").open("xb", buffering=0) as ledger:
        for job in reg["jobs"]:
            if not stop and failed and job["block"] == 0 and job["position"] == 0:
                stop = "guard failure"
            if not stop:
                stop = admission(root, reg, job, begin, charged)
            if stop:
                entry = dict(slot=job["slot"], blocked=stop)
            else:
                entry, clean = arm(root, reg, job, guard)
                charged += entry["bytes"]
                failed |= bool(entry["errors"])
                if not clean:
                    stop = "scratch retained"
            ledger.write(p.wire(entry))
            os.fsync(ledger.fileno())
            print(job["slot"], job["phase"], job["mode"], job["case"], job["arm"],
                  stop or entry.get("errors") or "ok", flush=True)
    return not (failed or stop)


def acquire(args):
    p.check(args.exclusive, "exclusive run declaration required")
    root = args.root.resolve(strict=True)
    reg = p.read(root/"plan.json", args.pin)
    with (p.HERE/"SHA256SUMS").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        (root/"workers").mkdir()  # also prevents a second attempt under the same plan
        try:
            pins.verify(reg)
            pins.recheck(root, reg)
        except Exception as exc:
            p.save(root/"preflight-failure.json", dict(reg=args.pin, utc=time.time_ns(),
                   error=type(exc).__name__, reason=str(exc)))
            raise
        t0 = time.monotonic_ns()
        start_hash = p.save(root/"begin.json", dict(reg=args.pin, tick=t0, utc=time.time_ns(),
                            exclusive=True, boot=reg["host"]["boot"]))
        success = dispatch(root, reg, t0)
        drift = None
        try:
            pins.recheck(root, reg)
        except Exception as exc:
            drift = dict(error=type(exc).__name__, reason=str(exc))
        t1 = time.monotonic_ns()
        close = p.save(root/"close.json", dict(reg=args.pin, begin=start_hash, tick=t1,
                       utc=time.time_ns(), boot=reg["host"]["boot"] if not drift else None,
                       drift=drift, ledger=p.file_hash(root/"index.jsonl")))
        print("close SHA-256", close, flush=True)
        if not success or drift or t1-t0 > pins.BUDGET*10**9:
            raise SystemExit(2)


if __name__ == "__main__":
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__)
    cmds = ap.add_subparsers(required=True)
    f = cmds.add_parser("freeze")
    f.set_defaults(action=freeze)
    f.add_argument("root", type=Path)
    f.add_argument("--base", type=Path, required=True)
    f.add_argument("--kit", required=True)
    f.add_argument("--candidate", type=Path, required=True)
    f.add_argument("--build-manifest", type=Path, required=True)
    f.add_argument("--build-pin", required=True)
    f.add_argument("--stock", type=Path)
    f.add_argument("--stock-manifest", type=Path)
    f.add_argument("--stock-pin")
    f.add_argument("--panel", choices=p.PANELS, required=True)
    f.add_argument("--blocks", choices=(8,), type=int, default=8)
    r = cmds.add_parser("acquire")
    r.set_defaults(action=acquire)
    r.add_argument("root", type=Path)
    r.add_argument("--pin", required=True)
    r.add_argument("--exclusive", action="store_true")
    opts = ap.parse_args()
    opts.action(opts)
