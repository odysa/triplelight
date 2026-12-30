"""Check Linux file-page residency immediately before each measured launch."""
import ctypes as ct
import mmap
import os
from pathlib import Path
import resource
import sys
import time
from contract import AS_LIMIT, LIMITS, require

LSB = bytes(i & 1 for i in range(256))
NAMES = ("v5/MANIFEST", "v5/dictionary.unified", "v5/osp", "v5/pos", "v5/pso", "v5/spo",
         "seg/dictionary.unified", "seg/graph.seg")


def present(fd, size):
    # Never read page contents or map more than 64 MiB at a time.
    require(sys.platform == "linux" and ct.sizeof(ct.c_long) == 8, "64-bit Linux required")
    libc = ct.CDLL(None, use_errno=True)
    libc.mmap.argtypes = [ct.c_void_p, ct.c_size_t, ct.c_int, ct.c_int, ct.c_int, ct.c_long]
    libc.mmap.restype = ct.c_void_p
    libc.munmap.argtypes = [ct.c_void_p, ct.c_size_t]
    libc.mincore.argtypes = [ct.c_void_p, ct.c_size_t, ct.c_void_p]
    total = 0
    for off in range(0, size, 64 << 20):
        length = min(64 << 20, size - off)
        addr = libc.mmap(None, length, 0, mmap.MAP_PRIVATE, fd, off)
        if addr == ct.c_void_p(-1).value:
            raise OSError(ct.get_errno(), "mmap")
        try:
            buf = ct.create_string_buffer((length + mmap.PAGESIZE - 1) // mmap.PAGESIZE)
            if libc.mincore(addr, length, buf):
                raise OSError(ct.get_errno(), "mincore")
            total += buf.raw.translate(LSB).count(b"\1")
        finally:
            if libc.munmap(addr, length):
                raise OSError(ct.get_errno(), "munmap")
    return total


def check(job, receipt):
    require(receipt["cap"] == [AS_LIMIT, AS_LIMIT], "address cap")
    require(receipt["slot"] == job["slot"] and receipt["cache"] == job["cache"], "hook identity")
    require(type(receipt["dt"]) is int and receipt["dt"] > 0, "cache clock")
    require(receipt["free"] >= LIMITS["min_free_mb"] << 20, "insufficient free space")
    require(receipt["pagesize"] in (4096, 16384, 65536), "unexpected page size")
    obs = receipt["passes"]
    require(type(obs) is list, "cache observation")
    if job["phase"] == "diag":
        require(job["cache"] == "natural" and obs == [], "diagnostic eviction")
        return
    require(job["cache"] == "cold" and 1 <= len(obs) <= 3, "cache passes")
    for attempt in obs:
        require(set(attempt) == set(NAMES) and
                all(type(n) is int and n >= 0 for n in attempt.values()), "incomplete cache pass")
    require(not any(obs[-1].values()) and all(any(o.values()) for o in obs[:-1]), "nonempty cache")


def hook(plan, event):
    job = event["job"]
    paths = plan["stores"]
    layout = "seg" if job["arm"].startswith("inc_") else "v5"
    require(event["store"] == paths[layout] and job == plan["jobs"][event["slot"]], "hook identity")
    start = time.monotonic_ns()
    passes = []
    if job["cache"] == "cold":
        files = {key: Path(paths[role]) / rel for key in NAMES for role, rel in [key.split("/")]}
        for _ in range(3):
            for path in files.values():
                with path.open("rb") as f:
                    os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            counts = {}
            for key, path in files.items():
                with path.open("rb") as f:
                    counts[key] = present(f.fileno(), os.fstat(f.fileno()).st_size)
            passes.append(counts)
            if not any(counts.values()):
                break
    fs = os.statvfs(event["scratch"])
    return dict(slot=event["slot"], cap=list(resource.getrlimit(resource.RLIMIT_AS)),
                free=fs.f_bavail * fs.f_frsize, load=os.getloadavg(), pagesize=mmap.PAGESIZE,
                cache=job["cache"], passes=passes, dt=time.monotonic_ns() - start)
