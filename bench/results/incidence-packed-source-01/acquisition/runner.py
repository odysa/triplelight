"""One-shot worker captures, stage seals and immutable input guard."""
import fcntl
import hashlib
import json
import math
import os
import platform
import stat
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from audit import HOME, HEADER, sha
from fixture import need
import model as m

SOURCE = "194ad9940296108cb60a6a5baf0404a80eca8cb4fabfa38a50edbfef42815c81"
ENV = {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C", "TZ": "UTC"}
FAULTS = {
    "extent": "unsupported image size", "footer": "bad footer",
    "order": "wrong predicate frame", "frame": "wrong predicate frame",
    "mode": "wrong predicate frame", "width": "bad stride", "stride": "bad stride",
    "hist_extent": "bad histogram length", "axis": "wrong axis length",
    "ends": "invalid E", "short_inverse": "bad inverse slot", "packed": "unknown packed axis",
}


def binary(value):
    return (json.dumps(value, sort_keys=True, separators=(",",":"), allow_nan=False)+"\n").encode()


def obj(file):
    raw = file.read_bytes()
    data = json.loads(raw)
    need(binary(data) == raw, "noncanonical JSON")
    return data


def write(path, raw):
    with path.open("xb") as stream:
        stream.write(raw)


def stamp(file):
    info = file.lstat()
    need(stat.S_ISREG(info.st_mode), "regular file")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def digest(file):
    expected = stamp(file)
    with file.open("rb") as f:
        mark = hashlib.file_digest(f, "sha256").hexdigest()
    need(stamp(file)==expected, "file changed")
    return mark


def fixed(path):
    need(path.is_absolute() and path == path.resolve(), "canonical absolute path")
    return path


def pin(mark):
    need(type(mark) is str and len(mark)==64 and all(x in "0123456789abcdef" for x in mark),
         "SHA-256")
    return mark


def listing(folder, skip):
    lines = []
    for file in sorted(folder.iterdir()):
        if file.name != skip:
            need(file.name.isascii() and not any(c.isspace() for c in file.name), "name")
            lines.append(digest(file)+"  "+file.name+"\n")
    return "".join(lines).encode()


def check(folder, name, seal):
    fixed(folder)
    need(digest(folder/name)==pin(seal) and sha(listing(folder, name))==seal, "seal")


def package(seal):
    check(HOME, "SHA256SUMS", seal)
    need(digest(HOME/"candidate.sha256")==SOURCE, "source pin")


def host():
    return dict(os=platform.system(), release=platform.release(), arch=platform.machine(),
                cpus=os.cpu_count(), python=platform.python_version(), clock="monotonic_ns")


@contextmanager
def immutable(exe, eh, image, ih):
    stamps = (stamp(fixed(exe)), stamp(fixed(image)))
    need(os.access(exe, os.X_OK) and stamps[0][:2] != stamps[1][:2], "executable")
    with image.open("rb") as mapped:
        fcntl.flock(mapped, fcntl.LOCK_SH|fcntl.LOCK_NB)
        def unchanged():
            opened = os.fstat(mapped.fileno())
            need((opened.st_dev, opened.st_ino)==stamps[1][:2], "generation identity")
            need((stamp(exe),stamp(image))==stamps, "generation change")
        def validate():
            unchanged()
            need(digest(exe)==eh and digest(image)==ih, "binary or graph digest")
            unchanged()
        validate()
        try:
            yield unchanged
        finally:
            validate()


@contextmanager
def attempt(folder):
    need(not fixed(folder).is_relative_to(HOME), "out of kit only")
    folder.mkdir(mode=0o700)
    try:
        yield
    except BaseException as exc:
        write(folder/"failure.json",binary(dict(kind=type(exc).__name__,message=str(exc))))
        write(folder/"INCOMPLETE.sha256",listing(folder, "INCOMPLETE.sha256"))
        raise


def jobs(stage):
    if stage == "mini":
        return ([[p,p,"trace",1,None] for p in m.VARIANTS]
                + [["repeat-"+p,p,"time",2,None] for p in reversed(m.VARIANTS)]
                + [["fault-"+f,"scan","trace",1,f] for f in sorted(FAULTS)])
    if stage == "freeze":
        return []
    if stage == "trace":
        return [[p,p,"trace",1,None] for p in m.BASE]
    if stage == "axes":
        return [[p,p,"trace",1,None] for p in m.FACTORS]
    need(stage=="time","stage")
    return [[f"leg{leg}-{p}",p,"time",2,None]
            for leg, order in enumerate((("guard","joint"),("joint","guard"))) for p in order]


def launch(job):
    return {"job":job, "env":ENV, "limit_s":240 if job[2]=="trace" else 420}


def capture(folder, job, exe, image):
    name, arm, kind, count, fault = job
    spec = launch(job)
    write(folder/(name+".launch"), binary(spec))
    with (folder/(name+".tsv")).open("xb") as out, (folder/(name+".err")).open("xb") as err:
        start = time.monotonic_ns()
        stop = start + spec["limit_s"]*10**9
        proc = subprocess.Popen([exe,image,arm,kind,str(count)], cwd=folder, env=ENV,
                                stdin=subprocess.DEVNULL, stdout=out, stderr=err)
        try:
            while True:
                pid, status, usage = os.wait4(proc.pid, os.WNOHANG)
                if pid:
                    break
                if time.monotonic_ns() >= stop:
                    # No other thread reaps this direct child. No external
                    # pid is used, and there is no post-wait signal race.
                    try:
                        os.kill(proc.pid, 9)
                    except ProcessLookupError:
                        pass
                    _, status, usage = os.wait4(proc.pid, 0)
                    break
                time.sleep(0.01)
            proc.returncode = os.waitstatus_to_exitcode(status)
            end = time.monotonic_ns()
        finally:
            if proc.returncode is None:
                proc.kill()
                proc.wait()
    rc = dict(start_ns=start, end_ns=end, elapsed_ns=end-start, status=proc.returncode,
              timeout=end>stop, user_s=usage.ru_utime, system_s=usage.ru_stime,
              rss_bytes=usage.ru_maxrss*(1 if sys.platform=="darwin" else 1024),
              major_faults=usage.ru_majflt,minor_faults=usage.ru_minflt)
    write(folder/(name+".rc"),binary(rc))
    need(not rc["timeout"] and rc["status"]==int(fault is not None), "worker failure "+name)


def validate(job, spec, rc, previous, raw, err):
    label, arm, mode, passes, fault = job
    need(spec==binary(launch(job)), "launch mismatch")
    natural = "start_ns end_ns elapsed_ns rss_bytes major_faults minor_faults status".split()
    floats = ("user_s","system_s")
    need(set(rc)==set(natural+list(floats)+["timeout"]), "status keys")
    need(all(type(rc[k]) is int and rc[k]>=0 for k in natural), "status numbers")
    need(all(type(rc[k]) is float and math.isfinite(rc[k]) and rc[k]>=0 for k in floats),
         "resource fields")
    need(rc["status"]==int(fault is not None) and rc["timeout"] is False, "incomplete worker")
    need(rc["start_ns"]>=previous and rc["rss_bytes"]>0 and
         0 < rc["elapsed_ns"] == rc["end_ns"]-rc["start_ns"] <= launch(job)["limit_s"]*10**9,
         "overlap, deadline or elapsed")
    if fault:
        need(err==f'Error: "{FAULTS[fault]}"\n'.encode(), "wrong failure "+label)
        header = b"" if fault=="extent" else ("\t".join(HEADER)+"\n").encode()
        need(raw==header,"partial answers on failure")
    else:
        need(not err,"unexpected diagnostic")
