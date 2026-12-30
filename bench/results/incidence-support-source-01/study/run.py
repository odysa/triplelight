"""Immutable registration, raw evidence and process receipts."""

from contextlib import contextmanager, ExitStack
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import signal
import stat
import subprocess
import sys
import time

import wire
from wire import need
import resource

HOME = Path(__file__).resolve().parent
ENV = {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C", "TZ": "UTC"}


def encode(x):
    return (
        json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()


def write(path, data):
    with path.open("xb") as f:
        f.write(data)


def obj(path):
    raw = path.read_bytes()
    data = json.loads(raw)
    need(raw == encode(data), f"canonical {path.name}")
    return data


def fixed(path):
    need(
        path.is_absolute() and path == path.resolve(),
        "canonical absolute paths required",
    )
    return path


def stamp(path):
    m = path.lstat()
    need(stat.S_ISREG(m.st_mode), "expected regular file")
    return m.st_dev, m.st_ino, m.st_size, m.st_ctime_ns, m.st_mtime_ns


def digest(path):
    first = stamp(path)
    with path.open("rb") as f:
        h = hashlib.file_digest(f, "sha256").hexdigest()
    need(stamp(path) == first, "file changed")
    return h


DEADLINES = {"mini":120,"real":7200}


def manifest(root,skip):
    return "".join(digest(x)+"  "+x.name+"\n" for x in sorted(root.iterdir())
                   if x.name!=skip).encode()


def verify(root,pin,filename="EVIDENCE.sha256"):
    fixed(root)
    need(digest(root/filename)==pin and
         hashlib.sha256(manifest(root,filename)).hexdigest()==pin,"inventory mismatch")


def seal(folder):
    payload = manifest(folder,"EVIDENCE.sha256")
    write(folder/"EVIDENCE.sha256",payload)
    pin = hashlib.sha256(payload).hexdigest()
    verify(folder,pin)
    return pin


@contextmanager
def fresh(folder):
    fixed(folder)
    need(not folder.is_relative_to(HOME),"fresh output outside kit required")
    folder.mkdir(mode=0o700)
    try:
        yield
    except BaseException as exc:
        write(folder/"failure.json",encode(dict(error=type(exc).__name__,message=str(exc))))
        write(folder/"INCOMPLETE.sha256",manifest(folder,"INCOMPLETE.sha256"))
        raise


@contextmanager
def immutable(files):
    """Input tuples are (path, SHA-256, exact size or None for a worker)."""
    with ExitStack() as stack:
        saved = {}
        ids = set()
        for path,expected,size in files:
            identity = stamp(fixed(path))
            need(identity[:2] not in ids,"input alias")
            ids.add(identity[:2])
            need(identity[2]==size if size is not None else os.access(path,os.X_OK),"size or execute bit")
            stream = stack.enter_context(path.open("rb"))
            fcntl.flock(stream,fcntl.LOCK_SH|fcntl.LOCK_NB)
            opened = os.fstat(stream.fileno())
            need(identity[:2]==(opened.st_dev,opened.st_ino),"changed at lock")
            saved[path] = (identity,expected)

        def check(rehash=False):
            for path,(identity,expected) in saved.items():
                need(stamp(path)==identity,"changed input")
                if rehash:
                    need(digest(path)==expected,"digest mismatch "+path.name)
        check(True)
        try:
            yield check
        finally:
            check(True)


def host():
    need(sys.platform in ("darwin","linux") and sys.maxsize>2**32 and sys.byteorder=="little",
         "unsupported platform")
    return dict(platform=sys.platform,release=platform.release(),machine=platform.machine(),
                python=platform.python_version(),cpus=os.cpu_count())


def usage(current, prior=None):
    def difference(field):
        return getattr(current,field)-(getattr(prior,field) if prior else 0)

    return dict(user_us=round(difference("ru_utime")*1000000),
                system_us=round(difference("ru_stime")*1000000),
                rss_peak_bytes=current.ru_maxrss*(1 if sys.platform=="darwin" else 1024),
                major_faults=difference("ru_majflt"),minor_faults=difference("ru_minflt"))


def capture(folder,job,exe,image):
    """Measure the pipe transaction and child resource use separately."""
    name = job["name"]
    write(folder/(name+".launch"),encode(job))
    receipt = {}
    hashes = wire.Commit()
    with (folder/(name+".stderr")).open("xb") as log:
        before = resource.getrusage(resource.RUSAGE_SELF)
        start = time.monotonic_ns()

        def watch(*_):
            if time.monotonic_ns()-start >= job["deadline_s"]*1000000000:
                raise TimeoutError(name)
            need(os.fstat(log.fileno()).st_size<=wire.MAXERR,"stderr ceiling")

        child = subprocess.Popen([exe,image,job["mode"]],cwd=folder,env=ENV,
                                 stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=log,
                                 bufsize=1<<20)
        old = signal.signal(signal.SIGALRM,watch)
        try:
            signal.setitimer(signal.ITIMER_REAL,1,1)
            hashes.consume(child.stdout,job["max_bytes"])
            _,status,cost = os.wait4(child.pid,0)
            child.returncode = os.waitstatus_to_exitcode(status)
            receipt["child"] = usage(cost)
            watch()
        except BaseException as exc:
            receipt["error"] = type(exc).__name__
            raise
        finally:
            signal.setitimer(signal.ITIMER_REAL,0)
            signal.signal(signal.SIGALRM,old)
            if child.returncode is None:
                try:
                    os.kill(child.pid,signal.SIGKILL)
                except ProcessLookupError:
                    pass
                _,status,cost = os.wait4(child.pid,0)
                child.returncode = os.waitstatus_to_exitcode(status)
                receipt["child"] = usage(cost)
            child.stdout.close()
            receipt.update(wall_ns=time.monotonic_ns()-start,exit=child.returncode,
                           supervisor=usage(resource.getrusage(resource.RUSAGE_SELF),before),
                           stream=hashes.record())
            write(folder/(name+".receipt"),encode(receipt))


def read(folder,job,facts):
    name = job["name"]
    need((folder/(name+".launch")).read_bytes()==encode(job),name+" launch")
    receipt = obj(folder/(name+".receipt"))
    need(set(receipt)=={"wall_ns","exit","child","supervisor","stream"},"worker interrupted")
    need(type(receipt["wall_ns"]) is int and 0<receipt["wall_ns"]<(job["deadline_s"]+1)*10**9,
         "wall")
    for cost in (receipt["child"],receipt["supervisor"]):
        need(set(cost)=={"user_us","system_us","rss_peak_bytes","major_faults","minor_faults"} and
             all(type(x) is int and x>=0 for x in cost.values()) and cost["rss_peak_bytes"]>0,
             "resource ledger")
    path = folder/(name+".stderr")
    need(stamp(path)[2]<=wire.MAXERR,"stderr ceiling")
    data = path.read_bytes()
    bad = job["reject"]
    need(type(receipt["exit"]) is int and receipt["exit"]==int(bool(bad)),name+" exit")
    if bad:
        need(receipt["stream"]==wire.fingerprint(b"") and data==('Error: "'+bad+'"\n').encode(),
             name+" refusal")
        return None
    return wire.parse(job["arm"],job["mode"],data,receipt["stream"],facts)
