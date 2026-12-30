"""Acquire immutable diagnostic or timed panels for two-edge pages."""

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
import register as pins
import threading
from types import SimpleNamespace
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
        expected = p.expected_launch(reg, job, w.scratch,
                                     getattr(w, "port", None))
        p.need("launch" not in receipt and exe == expected["argv"][0] and cwd is None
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
                        if marker in f.read(1 << 20):
                            break
                    time.sleep(.02)
                else:
                    raise RuntimeError("server startup")
                header, data = worker.post(self.port, b"SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }",
                                           4096, self.wall_limit)
                self.proof = data or b""
                p.need(header["status"] == "ok", "startup request")
                worker.check_count(data, self.args.expected_triples)
            else:
                self.proof = self.proc.stdout.readline(128)
                p.need(self.proof == f"ready {self.args.expected_triples}\n".encode(), "startup count")
            p.need(self.proc.poll() is None, "startup exit")

    def finish(self, rec):
        proc = self.proc
        if proc is None:
            return
        try:
            with worker.deadline(5):
                p.need(proc.poll() is None, "premature exit")
                if self.mode == "http":
                    os.kill(proc.pid, signal.SIGTERM)
                else:
                    proc.stdin.close()
                    p.need(proc.stdout.read(1) == b"", "trailing native data")
                pid, status, stats = os.wait4(proc.pid, 0)
                proc.returncode = os.waitstatus_to_exitcode(status)
                p.need(pid == proc.pid, "wrong child")
                rec.update(rss=stats.ru_maxrss * (1 if sys.platform == "darwin" else 1024), user_us=round(stats.ru_utime*1e6),
                           kernel_us=round(stats.ru_stime*1e6))
        finally:
            self.stop()
            rec["exit"] = proc.returncode


def start(w, reg, job, guard, record, log):
    previous = resource.getrlimit(resource.RLIMIT_FSIZE)
    cap = pins.DISK["file_bytes"]
    p.need(previous[0] == resource.RLIM_INFINITY or previous[0] >= cap, "file limit too small")
    try:
        resource.setrlimit(resource.RLIMIT_FSIZE, (cap, previous[1]))
        guard.active = reg, job, w, record
        w.start(environment=p.env(job, w.scratch), stderr=log)
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, previous)
        record.update(ready=b64encode(getattr(w, "proof", b"")).decode(), starts=w.starts,
                      ready_end=os.fstat(log.fileno()).st_size, ready_ns=time.monotonic_ns())
    p.need(record["launch"]["argv"] == w.proc.args and w.starts == 1, "startup roster")


class Sampler:
    """Maximum linked allocation under these worker-private temporary paths."""
    def __init__(self, root, record):
        self.root, self.record = root, record
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.loop)

    def measure(self):
        n = 0
        try:
            for f in self.root.rglob("*"):
                try:
                    if f.is_file() and not f.is_symlink():
                        n += f.stat().st_blocks * 512
                except FileNotFoundError:
                    continue
        except OSError as err:
            self.record["sampling_error"] = type(err).__name__
        self.record["samples"] += 1
        self.record["sampled_bytes"] = max(n, self.record["sampled_bytes"])

    def loop(self):
        while not self.stop.wait(.01):
            self.measure()

    def __enter__(self):
        self.record.update(samples=0, sampled_bytes=0)
        self.measure()
        self.thread.start()

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join()
        self.measure()


def arm(root, reg, job, guard, check):
    directory = evidence.folder(root, job)
    directory.mkdir()
    scratch = directory/"scratch"
    scratch.mkdir()
    program = p.executable(reg, job)
    w = Session(job["mode"], program["path"], SimpleNamespace(store=reg["store"], **reg["limits"]), str(scratch))
    data = reg["cases"][job["case"]]["text"].encode()
    w.log_path = directory/"stderr"
    rec = dict(slot=job["slot"], exe=program["sha"], load_before=os.getloadavg(),
               ready_end=0, ready_ns=0, calls=[])
    with Sampler(scratch, rec), w.log_path.open("xb", buffering=0) as log:
        rec["start"] = time.monotonic_ns()
        try:
            start(w, reg, job, guard, rec, log)
            for _ in range(evidence.calls(reg, job)):
                p.need(w.proc is not None and w.proc.poll() is None, "worker exited between calls")
                begin = time.monotonic_ns()
                status, body = w.ask(data)
                end = time.monotonic_ns()
                rec["calls"].append(dict(case=job["case"], begin=begin, end=end,
                                         stderr_end=os.fstat(log.fileno()).st_size, sent=p.digest(data),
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
    rec["log_sha"] = p.digest(raw)
    path = directory/"worker.json"
    token = p.save(path, rec)
    verdict = evidence.inspect(reg, job, rec, raw, check)
    return dict(slot=job["slot"], receipt=token, errors=verdict["errors"],
                bytes=path.stat().st_size + len(raw)), rec["scratch_empty"], verdict


def admission(root, reg, job, begin, charged):
    # Leave room for one capped child log, bounded bodies and controller metadata.
    if time.monotonic_ns() - begin > (reg["seconds"])*10**9:
        return "session limit"
    if (charged + (8 << 20) > pins.DISK["session_bytes"]
            or shutil.disk_usage(root).free < pins.DISK["min_free"]):
        return "disk limit"
    exe = p.executable(reg, job)
    path = Path(exe["path"])
    if path.is_symlink() or not path.is_file() or pins.stamp(path) != exe["stamp"]:
        return "executable drift"
    return ""


def dispatch(root, reg, phase, tick, check, gates):
    guard = LaunchGuard()
    sys.addaudithook(guard)
    charged, stop, failed = 8 << 20, "", False
    with (root/phase/"ledger.jsonl").open("xb", buffering=0) as log:
        for job in evidence.roster(reg, phase):
            if not stop:
                stop = admission(root, reg, job, tick, charged)
            gate = (gates or {}).get(evidence.cell(job))
            denied = gate and job["arm"] not in gate["allowed"]
            if stop or denied:
                reason = stop or "diagnostic gate "+gate["reason"]
                row = dict(slot=job["slot"], blocked=reason)
                failed = True
            else:
                row, clean, result = arm(root, reg, job, guard, check)
                failed |= bool(row["errors"])
                if gate and any(x.get("order") != gate["order"] for x in result["details"]):
                    row["changed"] = True
                    failed = True
                charged += row["bytes"]
                if not clean:
                    stop = "retained scratch"
            log.write(p.wire(row))
            os.fsync(log.fileno())
            print(job["slot"], job["mode"], job["case"], job["arm"],
                  row.get("blocked") or row.get("errors") or ("changed" if row.get("changed") else "ok"),
                  flush=True)
    return not failed


def acquire(a):
    root = a.root.resolve(strict=True)
    reg = p.read(root/"plan.json", a.pin)
    phase = a.phase
    p.need(a.exclusive, "declare session exclusivity")
    with (p.HERE/"SHA256SUMS").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        (root/phase).mkdir()
        gates, diagnostic = None, None
        try:
            pins.recheck(root, reg)
            check = p.checker(a.oracle, reg["oracle"], reg["cases"])
            if phase == "diagnose":
                (root/"workers").mkdir()
            else:
                diagnostic = a.diagnostic
                old = evidence.replay(root, reg, "diagnose", a.pin, diagnostic, check)
                p.need(old["valid"], "untrusted diagnostic session")
                gates = evidence.gates(reg, old["facts"])
        except Exception as e:
            p.save(root/phase/"preflight.json", dict(why=str(e), plan=a.pin, utc=time.time_ns()))
            raise
        tick = time.monotonic_ns()
        begin = p.save(root/phase/"begin.json", dict(phase=phase, plan=a.pin, utc=time.time_ns(),
                       tick=tick, exclusive=True, boot=reg["host"]["boot"]))
        ok = dispatch(root, reg, phase, tick, check, gates)
        drift = ""
        try:
            pins.recheck(root, reg)
            p.checker(a.oracle, reg["oracle"], reg["cases"])
            p.need(p.sha(root/"plan.json") == a.pin, "changed registration")
        except Exception as e:
            drift = type(e).__name__+" "+str(e)
        close = p.save(root/phase/"close.json",
                       dict(phase=phase, plan=a.pin, diagnostic=diagnostic, begin=begin, tick=time.monotonic_ns(),
                            utc=time.time_ns(), boot=pins.boot(), drift=drift,
                            ledger=p.sha(root/phase/"ledger.jsonl")))
        print(phase+"_sha="+close, flush=True)
        if drift or not ok:
            raise SystemExit(2)


def command():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    actions = cli.add_subparsers(dest="phase", required=True)
    for name in ("freeze", "diagnose", "time"):
        ap = actions.add_parser(name)
        ap.add_argument("root", type=Path)
        ap.add_argument("--oracle", type=Path)
        if name != "freeze":
            ap.set_defaults(action=acquire)
            ap.add_argument("--pin", required=True)
            ap.add_argument("--exclusive", action="store_true")
            if name == "time":
                ap.add_argument("--diagnostic", required=True)
            continue
        ap.set_defaults(action=pins.freeze)
        for opt in ("candidate", "stock", "fixture", "store"):
            ap.add_argument("--"+opt, type=Path, required=True)
        for opt in ("kit", "candidate-pin", "stock-pin", "queries-pin"):
            ap.add_argument("--"+opt, required=True)
        ap.add_argument("--oracle-pin")
        ap.add_argument("--scope", default="small")
        ap.add_argument("--cases", nargs="+", default=[])
        ap.add_argument("--modes", nargs="+", choices=p.PROGRAMS, default=["ids", "http"])
        ap.add_argument("--blocks", type=int, default=6)
        ap.add_argument("--calls", type=int, default=5)
        ap.add_argument("--timeout", type=int, default=10)
        ap.add_argument("--memory", type=int, default=1024)
        ap.add_argument("--seconds", type=int, default=3600)
        ap.add_argument("--standalone", action="store_true")
    args = cli.parse_args()
    args.action(args)


if __name__ == "__main__":
    command()
