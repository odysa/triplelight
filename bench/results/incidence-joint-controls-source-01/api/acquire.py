"""POSIX-only collection of one isolated stock snapshot. Never used for replay."""
import base64
from contextlib import contextmanager
from hashlib import file_digest
import os
from pathlib import Path
import resource
import signal
import socket
import subprocess
import time

from spec import HOST, LIMITS, MODES, STORE, TRIPLES, emit, listener, need, pack, read, registration, request, sha
from wire import FrameError, Recorder, grade

now = time.monotonic_ns


class Cancelled(Exception):
    pass


class DeadlineExceeded(Exception):
    pass


def alarm(*_):
    raise DeadlineExceeded()


@contextmanager
def deadline(seconds):
    prior = signal.signal(signal.SIGALRM, alarm)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, prior)


def bounds():
    # Child-only limits. No CPU affinity or throughput measurement.
    for key, maximum in ((resource.RLIMIT_CORE, 0), (resource.RLIMIT_CPU, LIMITS["process_cpu_s"]),
                         (resource.RLIMIT_FSIZE, LIMITS["stderr_bytes"])):
        _, hard = resource.getrlimit(key)
        n = min(hard, maximum) if hard != resource.RLIM_INFINITY else maximum
        resource.setrlimit(key, (n, n))


def stamp(path):
    st = path.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def identity(path, expected):
    need(path.is_file() and not path.is_symlink() and os.access(path, os.X_OK), "missing executable")
    before = stamp(path)
    with path.open("rb") as f:
        mark = file_digest(f, "sha256").hexdigest()
    need(mark == expected and before == stamp(path), "binary hash or stat changed")
    return dict(path=str(path), bytes=before[2], sha256=mark)


def snapshot(work, mark):
    root = work/"store"
    try:
        need(sha(read(work/"tiny.nt")) == mark and not root.is_symlink()
             and {p.name for p in root.iterdir()} == STORE, "store inventory")
        info = {}
        for name in sorted(STORE):
            path = root/name
            st = path.lstat()
            buf = read(path)
            need(buf and st.st_nlink == 1, "linked or empty store file")
            info[name] = dict(sha256=sha(buf), bytes=len(buf), inode=st.st_ino,
                              device=st.st_dev, mtime=st.st_mtime_ns, ctime=st.st_ctime_ns)
        return info
    except (OSError, ValueError):
        return None


def wait_listener(proc, log, port):
    marker = listener(port)
    while proc.poll() is None:
        raw = read(log, 1 << 20)
        if marker in raw:
            lines = [x for x in raw.splitlines(keepends=True) if b"serving SPARQL at " in x]
            if lines != [marker]:
                raise FrameError("listener_error")
            return
        time.sleep(0.01)
    raise FrameError("worker_exit")


def call(mode, row, proc, launch, log, port):
    ready = row is None
    expected = TRIPLES if ready else row["expected"]
    req = request(mode, port, None if ready else row["text"])
    rec = Recorder()
    start = now()
    opening = log.stat().st_size
    event = dict(slot=0 if ready else row["position"], key="ready" if ready else row["key"],
                 request=sha(req), attempted=False, sent=False, start=start, before=opening,
                 fence=opening, error=None, observed=None)
    bound = LIMITS["startup_s"] if ready else LIMITS["query_s"]+LIMITS["grace_s"]
    try:
        budget = min(bound, LIMITS["worker_s"] - (start-launch)/1e9)
        if budget <= 0:
            raise FrameError("worker_budget")
        with deadline(budget):
            if proc.poll() is not None:
                raise FrameError("worker_exit")
            if mode == "http":
                if ready:
                    wait_listener(proc, log, port)
                    event["fence"] = log.stat().st_size
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as channel:
                    channel.settimeout(budget)
                    channel.connect((HOST, port))
                    if proc.poll() is not None:
                        raise FrameError("worker_exit")
                    event["attempted"] = True
                    channel.sendall(req)
                    event["sent"] = True
                    with channel.makefile("rb") as stream:
                        parsed, body = rec.decode(stream, mode, ready)
            else:
                if not ready:
                    event["attempted"] = True
                    if proc.stdin.write(req) != len(req):
                        raise FrameError("short_write")
                    proc.stdin.flush()
                    event["sent"] = True
                parsed, body = rec.decode(proc.stdout, mode, ready)
        event["observed"] = grade(parsed, body, expected)
    except FrameError as exc:
        event["error"] = str(exc)
    except (DeadlineExceeded, TimeoutError):
        event["error"] = "client_timeout"
    except OSError:
        event["error"] = "transport_error"
    event.update(end=now(), after=log.stat().st_size, reply=base64.b64encode(rec.raw).decode("ascii"))
    return event


def exchanges(mode, rows, proc, launch, log, port, events):
    with events.open("xb") as stream:
        for row in [None, *rows]:
            event = call(mode, row, proc, launch, log, port)
            stream.write(pack(event))
            stream.flush()
            if event["error"]:
                return event["error"]
            if row is None and event["observed"]["grade"] not in ("ready", "match"):
                return "bad_ready"
    return None


def end_group(proc, mode, normal, output):
    action = "natural"
    if proc.stdin:
        try:
            proc.stdin.close()
        except BrokenPipeError:
            pass
    if proc.poll() is None:
        if mode == "http" or not normal:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                action = "term"
            except ProcessLookupError:
                pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            action = "kill"
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait(timeout=5)
    try:
        os.killpg(proc.pid, 0)
    except ProcessLookupError:
        pass
    else:
        # A launcher must never leave a process behind.
        os.killpg(proc.pid, signal.SIGKILL)
        raise RuntimeError("residual child process group")
    if proc.stdout:
        output.write(proc.stdout.read(1 << 20))
        proc.stdout.close()
    return action, proc.returncode


def process(name, plan, rows, evidence):
    cfg = plan["commands"][name]
    log = evidence/(name+".err")
    record = dict(start=now(), error=None, exit=None, shutdown="absent")
    with log.open("xb") as err, (evidence/(name+".out")).open("xb") as out:
        ids = name == "ids"
        try:
            proc = subprocess.Popen(cfg["argv"], env=cfg["env"], cwd=cfg["cwd"],
                                    stdin=subprocess.PIPE if ids else subprocess.DEVNULL,
                                    stdout=subprocess.PIPE if ids else out,
                                    stderr=err, close_fds=True, start_new_session=True,
                                    preexec_fn=bounds)
        except (OSError, subprocess.SubprocessError):
            record["error"] = "launch_error"
        else:
            normal = False
            try:
                if name in MODES:
                    record["error"] = exchanges(name, rows, proc, record["start"], log, plan["port"],
                                                 evidence/(name+".jsonl"))
                else:
                    try:
                        proc.wait(timeout=LIMITS["setup_s"])
                    except subprocess.TimeoutExpired:
                        record["error"] = "setup_timeout"
                normal = record["error"] is None
            finally:
                record["shutdown"], record["exit"] = end_group(proc, name, normal, out)
    record["end"] = now()
    return record


def collect(args, rows, source):
    from spec import setup_ok
    binaries = {mode: identity(getattr(args, mode).resolve(strict=True), getattr(args, mode+"_sha"))
                for mode in MODES}
    stamps = {mode: stamp(Path(entry["path"])) for mode, entry in binaries.items()}
    root = args.out.resolve()
    need(not args.out.is_symlink() and not root.exists() and root.parent.is_dir()
         and not root.is_relative_to(source) and not root.is_relative_to(Path(__file__).resolve().parent),
         "fresh out outside both kits required")
    input_bytes = read(source/"tiny.nt")
    root.mkdir(mode=0o700)
    work, evidence = root/"work", root/"evidence"
    work.mkdir()
    (work/"scratch").mkdir()
    evidence.mkdir()
    emit(work/"tiny.nt", input_bytes)
    steps = {}
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reservation:
        reservation.bind((HOST, 0))
        port = reservation.getsockname()[1]
        plan = registration(args.kit, rows, binaries, args.build_pin, root, port, sha(input_bytes))
        emit(evidence/"plan.json", pack(plan))
        print("REGISTERED", sha(pack(plan)), flush=True)
        for name in ("build", "inspect", *MODES):
            if name == "http":
                reservation.close()
            mode = "ids" if name == "ids" else "http"
            need(stamp(Path(binaries[mode]["path"])) == stamps[mode], "binary changed before launch")
            step = process(name, plan, rows, evidence)
            step["snapshot"] = snapshot(work, plan["tiny_sha256"])
            steps[name] = step
            print("STEP", name, step["exit"], step["error"], flush=True)
            if name not in MODES and not setup_ok(name, step, read(evidence/(name+".out"))):
                break
            if step["snapshot"] != steps["build"]["snapshot"]:
                break
    binary_stable = True
    for mode, meta in binaries.items():
        path = Path(meta["path"])
        try:
            binary_stable &= stamp(path) == stamps[mode] and identity(path, meta["sha256"]) == meta
        except (OSError, ValueError):
            binary_stable = False
    emit(evidence/"receipts.json", pack(dict(steps=steps, binary_stable=binary_stable,
                                            fixture_stable=read(work/"tiny.nt") == input_bytes)))
    return evidence
