"""Trusted single-process executables. Private receipts stay outside the source kit."""
from contextlib import ExitStack, contextmanager
import ctypes
import fcntl
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
from time import monotonic_ns as now, sleep

from common import (MIB, NS, POLICY, SEAL, SEG, SOURCES, digest, load,
                    need, physical, pin, save, sha, stamp, verify)
from truth import authority


def machine(kind):
    if sys.platform == "darwin":
        data = ctypes.create_string_buffer(128)
        length = ctypes.c_size_t(len(data))
        rc = ctypes.CDLL(None).sysctlbyname(b"kern.bootsessionuuid", data,
                                            ctypes.byref(length), None, 0)
        need(rc == 0 and len(data.value) == 36, "boot identity")
        boot = data.value
    else:
        need(kind == "tiny" and sys.platform == "linux", "Darwin required")
        boot = Path("/proc/sys/kernel/random/boot_id").read_bytes().strip()
    need(kind == "tiny" or os.uname().machine == "arm64", "Apple silicon acquisition")
    return [sys.platform, os.uname().machine, digest(boot)]


def free(path):
    disk = os.statvfs(path)
    need(disk.f_frsize*disk.f_bavail >= POLICY["floor_bytes"], "free disk floor")


def entries(args):
    files, witness = {}, None
    def include(label, filename, mark, size=None):
        f = physical(filename)
        metadata = stamp(f.lstat())
        need(0 < metadata[2] and (metadata[2] == size if size is not None else metadata[2] <= 32*MIB),
             "input extent "+label)
        if label in SOURCES:
            need(os.access(f, os.X_OK) and sha(f, 32*MIB) == pin(mark), "worker digest")
        files[label] = dict(path=str(f), stamp=metadata, sha=pin(mark))
    size, mark = SEG[args.kind]
    include("seg", args.seg, mark, size)
    for label in SOURCES:
        include(label, *getattr(args, label))
    need((args.kind == "real") == bool(args.hist), "real requires HIST and its detached digest")
    if args.hist:
        root, hp = args.hist
        root = physical(root)
        members = verify(root, hp)
        witness = dict(inventory=(root/SEAL).read_text("ascii"),
                       registration=load(root/"registration.json"), report=load(root/"report.json"))
        authority(args.kind, hp, witness)
        for name, mark in (members | {SEAL: hp}).items():
            f = root/name
            include("hist/"+name, f, mark, f.stat().st_size)
    return files, witness


def layout(entries):
    return {name: [item["stamp"][2], item["sha"]] for name, item in entries.items()}


def acquired(root, mark):
    files = verify(root, mark)
    return {f"acquire/{name}": dict(path=str(root/name), stamp=stamp((root/name).lstat()), sha=token)
            for name, token in (files | {SEAL: mark}).items()}


@contextmanager
def guarded(files):
    with ExitStack() as stack:
        active = []
        claimed = set()
        for key, obj in files.items():
            p = physical(obj["path"])
            saved = obj["stamp"]
            inode = tuple(saved[:2])
            need(stamp(p.lstat()) == saved and inode not in claimed, "drift or alias "+key)
            claimed.add(inode)
            handle = stack.enter_context(p.open("rb"))
            fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
            active.append((key, p, saved, handle))
        def steady():
            for key, p, saved, handle in active:
                need(stamp(os.fstat(handle.fileno())) == saved == stamp(p.lstat()), "drift "+key)
        def scan():
            steady()
            start = now()
            for key, p, saved, handle in active:
                need(sha(p, saved[2]) == files[key]["sha"], "identity "+key)
            steady()
            return dict(ns=now()-start, files=layout(files))
        steady()
        yield steady, scan


def observe(out, cwd, files, job, start, steady):
    record = dict(job=job, killed=False, exit=None)
    child = None
    key = out/"events"/job["key"]
    stdout = key.with_suffix(".out")
    stderr = key.with_suffix(".err")
    binary = files[job["worker"]]["path"]
    argv = [binary]+[files["seg"]["path"] if arg == "@seg" else arg for arg in job["args"]]
    def limits():
        for rid, value in ((resource.RLIMIT_CPU, job["timeout"]), (resource.RLIMIT_CORE, 0),
                           (resource.RLIMIT_FSIZE, POLICY["file_bytes"])):
            resource.setrlimit(rid, (value, value))

    def reap(block):
        pid, status, usage = os.wait4(child.pid, 0 if block else os.WNOHANG)
        if not pid:
            return False
        child.returncode = os.waitstatus_to_exitcode(status)
        ended = now()-start
        record.update(end_ns=ended, wall_ns=ended-record["start_ns"], exit=child.returncode,
                      rss_bytes=usage.ru_maxrss*(1 if sys.platform == "darwin" else 1024),
                      user_us=int(usage.ru_utime*10**6), system_us=int(usage.ru_stime*10**6),
                      major=usage.ru_majflt, minor=usage.ru_minflt)
        return True

    try:
        steady()
        free(out)
        with stdout.open("xb") as so, stderr.open("xb") as se:
            begin = now()
            deadline = min(start + POLICY["ttl_s"]*NS, begin + job["timeout"]*NS)
            need(begin < deadline, "phase expiry")
            record["start_ns"] = begin-start
            child = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=so, stderr=se,
                                      close_fds=True, start_new_session=True, preexec_fn=limits,
                                      env={"LC_ALL":"C", "TZ":"UTC", "PATH":"/usr/bin:/bin"})
            next_check = begin
            while not reap(False):
                instant = now()
                if instant >= deadline:
                    raise TimeoutError("process or stage deadline")
                if instant >= next_check:
                    free(out)
                    steady()
                    need(max(stdout.stat().st_size, stderr.stat().st_size) <= POLICY["stdio_bytes"],
                         "stdio ceiling")
                    next_check = instant + NS//10
                sleep(POLICY["poll_ms"]/1000)
            need(start+record["end_ns"] <= deadline, "late exit")
            steady()
            free(out)
    finally:
        if child is not None and child.returncode is None:
            record["killed"] = True
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            reap(True)
        save(key.with_suffix(".json"), record)
    need(record["exit"] == 0 and not record["killed"], "worker status "+job["key"])
    need(0 < record["rss_bytes"] <= POLICY["peak_bytes"], "worker peak RSS")
    need(stderr.stat().st_size == 0 and stdout.stat().st_size <= POLICY["stdio_bytes"],
         "unexpected output")
    if job["args"][0] != "run":
        need(stdout.stat().st_size == 0, "unexpected build stdout")
    return record, stdout.read_bytes().decode("ascii")
