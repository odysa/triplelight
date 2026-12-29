"""Single-process starts, detached file identities and serial, bounded transports."""
from contextlib import contextmanager
import http.client
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
import traceback

import framed
import oracle as o
import protocol as p

now = time.monotonic_ns


@contextmanager
def deadline(seconds):
    def stop(*_):
        raise TimeoutError("session deadline")
    old = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def image(path, suite):
    expected = p.DATABASES[suite]["base"]
    p.require(path.is_dir() and not path.is_symlink(), "invalid snapshot")
    p.require(set(f.name for f in path.iterdir()) == expected.keys(), "unexpected base file set")
    for k, ref in expected.items():
        f = path / k
        p.require(f.is_file() and not f.is_symlink() and f.stat().st_size == ref["bytes"]
                  and p.digest(f) == ref["sha"], f"snapshot drift {suite}/{k}")


def clone(src, dest, suite):
    """One detached private copy per suite. Never link to the original."""
    dest.mkdir()
    for name in p.DATABASES[suite]["base"]:
        a, b = src / name, dest / name
        if sys.platform == "darwin":
            subprocess.run(["/bin/cp", "-c", str(a), str(b)], check=True, timeout=90)
        else:
            shutil.copyfile(a, b)
        p.require(not b.is_symlink() and not a.samefile(b) and b.stat().st_nlink == 1, "clone aliases original")
        b.chmod(0o400)
    image(dest, suite)


def prepare(root, job):
    store = root / job["store"]
    master = root / job["suite"]
    base = store / "base-0"
    if job["opening"] == "fresh":
        store.mkdir()
        base.mkdir()
        for name in p.DATABASES[job["suite"]]["base"]:
            os.link(master / name, base / name)
        (store / "CURRENT").write_bytes(b"base-0\n")
    p.require((store / "CURRENT").read_bytes() == b"base-0\n", "generation drift")
    for name in p.DATABASES[job["suite"]]["base"]:
        p.require((master/name).samefile(base/name), "view detached")
    return store


def sidecar(store, suite):
    file = store / "stats-0.v1"
    if not file.exists():
        return None
    stat = file.stat()
    p.require(file.is_file() and not file.is_symlink() and 88 < stat.st_size <= 1 << 30, "statistics file")
    with file.open("rb") as f:
        h = f.read(88)
        p.require(h[:16] == b"TLSIDE01" + bytes(8) and h[16:48].hex() == p.DATABASES[suite]["base"]["MANIFEST"]["sha"]
                  and int.from_bytes(h[48:56], "little") == stat.st_size-88, "statistics header")
        sha = p.sha256()
        while piece := f.read(262144):
            sha.update(piece)
        p.require(sha.digest() == h[56:], "statistics checksum")
    return dict(bytes=stat.st_size, payload=sha.hexdigest(), inode=stat.st_ino, modified=stat.st_mtime_ns)


def drain(job, out, proc, port, stream, end):
    until = now() + p.SETTINGS["startup_timeout"] * 10**9
    while True:
        text = os.pread(stream.fileno(), 131072, 0)
        p.require(proc.poll() is None and b"statistics failed" not in text, "startup")
        if b"statistics ready after " in text:
            end["ready_ns"] = now()
            break
        if now() >= until:
            raise TimeoutError("statistics deadline")
        time.sleep(.025)
    answers = out / "answers"
    answers.mkdir()
    for index, turn, key in p.calls(job):
        query = o.query(key).read_bytes()
        headers = {"Content-Type": "application/sparql-query", "Accept": "application/sparql-results+json",
                   "Connection": "close"}
        client = http.client.HTTPConnection("127.0.0.1", port, timeout=p.SETTINGS["exchange_timeout"])
        try:
            start = now()
            client.request("POST", "/sparql", query, headers)
            with client.getresponse() as response:
                raw = framed.read(response, p.SETTINGS["max_response"])
                stop = now()
                status = response.status
        finally:
            client.close()
        (answers / f"{index}-{turn}.json").write_bytes(raw)
        stream.write(f"HTTP {index} {turn} {status} {stop-start} {start} {stop}\n".encode())


def finish(proc, terminate):
    if proc.returncode is not None:
        return dict(rc=proc.returncode, prematurely_reaped=True)
    if terminate:
        try:
            os.killpg(proc.pid, terminate)
        except ProcessLookupError:
            pass
    forced = False
    try:
        with deadline(6):
            _, status, r = os.wait4(proc.pid, 0)
    except TimeoutError:
        forced = True
        os.killpg(proc.pid, signal.SIGKILL)
        _, status, r = os.wait4(proc.pid, 0)
    proc.returncode = os.waitstatus_to_exitcode(status)
    return dict(rc=proc.returncode, forced=forced, rss_bytes=r.ru_maxrss * (1 if sys.platform == "darwin" else 1024),
                user_seconds=r.ru_utime, system_seconds=r.ru_stime)


def session(plan, root, job):
    out = root / "captures" / job["name"]
    out.mkdir()
    http_mode = job["api"] == "http"
    port = None
    if http_mode:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
    start = p.command(plan, job, port)
    p.write(out / "launch.json", start)
    end = {}
    proc = None
    stop = signal.SIGKILL
    try:
        store = prepare(root / "scratch", job)
        end["before"] = sidecar(store, job["suite"])
        p.require(bool(end["before"]) == (not http_mode and job["opening"] == "reopen"),
                  "wrong sidecar state at start")
        exe = plan["stock" if job["arm"] == "S" else "trial"][job["api"]]
        p.require(p.digest(Path(exe["file"])) == exe["sha"], "binary changed")
        with (out / "stream").open("x+b", buffering=0) as stream:
            end["start_ns"] = now()
            with deadline(p.SETTINGS["session_timeout"]):
                proc = subprocess.Popen(start["argv"], env=start["env"], cwd=out,
                                        stdin=subprocess.DEVNULL, stdout=stream,
                                        stderr=subprocess.STDOUT, start_new_session=True)
                end["pid"] = proc.pid
                if http_mode:
                    drain(job, out, proc, port, stream, end)
                    stop = signal.SIGTERM
                else:
                    # A process can block while waiting for stats or executing a query.
                    # Reap exactly once to retain its individual high-water RSS.
                    _, status, r = os.wait4(proc.pid, 0)
                    proc.returncode = os.waitstatus_to_exitcode(status)
                    end.update(rc=proc.returncode, forced=False,
                               rss_bytes=r.ru_maxrss * (1 if sys.platform=="darwin" else 1024),
                               user_seconds=r.ru_utime, system_seconds=r.ru_stime)
    except Exception:
        end["error"] = traceback.format_exc()
    finally:
        if proc and "rc" not in end:
            end.update(finish(proc, stop))
        end["exit_ns"] = now()
        try:
            end["after"] = sidecar(root / "scratch" / job["store"], job["suite"])
        except Exception:
            end["stats_error"] = traceback.format_exc()
        p.write(out / "exit.json", end)
