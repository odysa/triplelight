#!/usr/bin/env python3
"""Same-boot physical-layout ablations on dedicated, disposable build directories."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import ctypes
from hashlib import sha256 as hash_bytes
import json
import os
from pathlib import Path
import platform
import stat
import mmap
import sys
import tempfile
import threading
import time

from run_queries import canonical, load_queries
from storage import boot_id, measure, sha256, store_files

sys.path.insert(0, str(Path(__file__).resolve().parent / "wdbench"))
from worker import session


# Existing immutable snapshots are never opened for writing. A complete
# palindrome gives each arm the same average position within a block.
FILES = ("MANIFEST", "dictionary.unified", "spo", "pso", "osp", "pos")
EXECUTABLES = ("triplelight", "wdbench-ids")
CAP_LIMITS = {"cap500": 500, "cap1000": 1000}
PROFILES = {f"profile{limit}": name for name, limit in CAP_LIMITS.items()}
CAPS = {**CAP_LIMITS, **{name: CAP_LIMITS[control] for name, control in PROFILES.items()}}
NAMES = {
    "main": ("main", "off", "off"),
    "control": ("share", "off", "off"),
    "transpose": ("share", "transpose", "off"),
    "shared": ("share", "share", "off"),
    "packing_control": ("fast", "off", "off"),
    "packing": ("fast", "off", "off"),
    "gap": ("adaptive", "off", "gap"),
    "dictionary": ("adaptive", "off", "dict"),
    "adaptive": ("adaptive", "off", "all"),
    "combined": ("adaptive", "share", "all"),
    "filtered": ("adaptive", "filter", "all"),
    "budget": ("adaptive", "budget", "all"),
    "balance": ("adaptive", "balance", "all"),
    "codec": ("codec", "off", "off"),
    "codec_all": ("codec", "off", "all"),
    "unbuffered": ("chunks", "balance", "all"),
    "buffered": ("chunks", "balance", "all"),
    "sliced_plain": ("slice", "slice", "off"),
    "sliced": ("slice", "slice", "all"),
    "coalesced": ("slice", "slice", "all"),
    "direct": ("direct", "slice", "all"),
    "direct_coalesced": ("direct", "slice", "all"),
    **{name: ("cap", "cap", "all") for name in CAP_LIMITS},
    **{name: ("profile", "cap", "all") for name in PROFILES},
}


def settings(arm):
    """Pin packer and reader switches separately on physically identical stores."""
    value = "1" if arm == "packing" else "0"
    switches = {"TL_FAST_V5": value}
    if NAMES[arm][1] in {"budget", "balance", "slice", "cap"}:
        switches["TL_POS_READS_PER_K"] = "1000"
    if arm in CAPS:
        switches["TL_POS_CALLS_PER_K"] = str(CAPS[arm])
    if arm in PROFILES:
        switches["TL_POS_PROFILE"] = "measure"
    if arm in {"unbuffered", "buffered"}:
        switches["TL_POS_GROUP_KIB"] = "64" if arm == "buffered" else "0"
    read = {"TL_FAST_V5": value}
    if NAMES[arm][1] == "slice":
        read["TL_POS_COALESCE_BYTES"] = "128" if arm in {"coalesced", "direct_coalesced"} else "0"
    return {"build": switches, "query": read}


def formats(arm):
    _, share, adaptive = NAMES[arm]
    magic = "RDFIDX05" if adaptive == "off" else "RDFIDX06"
    versions = dict.fromkeys(FILES[2:], magic)
    if share != "off":
        first = {"share": 1, "transpose": 1, "filter": 3, "budget": 3, "balance": 5, "slice": 7, "cap": 9}[share]
        versions["pos"] = f"RDFPOS{first + int(adaptive != 'off'):02}"
    return versions


def check_pair(releases):
    for row in releases.values():
        require(set(row) == set(EXECUTABLES) and all(len(bytes.fromhex(h)) == 32 for h in row.values()),
                "missing worker identity")
    if "packing_control" in releases:
        require("packing" in releases, "missing fast V5 arm")
        pair = releases["packing_control"]
        require(all(releases["main"][exe] != pair[exe] for exe in EXECUTABLES), "main must be a separate build")
        for arm, hashes in releases.items():
            if NAMES[arm][0] in ("fast", "adaptive"):
                require(hashes == pair, "packing and adaptive workers must use identical executables")
    for measured, control in PROFILES.items():
        if measured in releases:
            require(releases.get(control) == releases[measured],
                    f"{measured} and {control} require identical executables")


def measure_pos_requests(name, arms):
    return name in CAPS or (name in ("direct", "direct_coalesced") and not CAPS.keys().isdisjoint(arms))


def verify_samples(snapshots, windows):
    from verify_frames import compare, pos_requests
    selection = dict(prefix=None, samples=windows, width=2, seed=44)
    checks = {}
    for name, db in snapshots.items():
        if name == "main":
            continue
        checks[name] = [compare(snapshots["main"], db, perm, selection) for perm in FILES[2:]]
        if measure_pos_requests(name, snapshots):
            gap = int(settings(name)["query"].get("TL_POS_COALESCE_BYTES", 0))
            stats = pos_requests(db / "pos", gap)
            if name in CAPS:
                require(stats["osp_calls"] <= stats["frames"] * CAPS[name] // 1000, "POS cap exceeded")
            checks[name][-1]["full_scan"] = stats
    return checks


def require(predicate, reason):
    if not predicate:
        raise RuntimeError(reason)


def schedule(names, blocks):
    for b in range(blocks):
        arms = names[b % len(names):] + names[:b % len(names)]
        for arm in arms + arms[::-1]:
            yield b, arm


@contextmanager
def controls(share, adaptive, scratch, extra=None):
    saved = os.environ.copy()
    try:
        for key in saved:
            if key.startswith(("TL_", "TRIPLELIGHT_")):
                os.environ.pop(key, None)
        os.environ.update(extra or {})
        os.environ.update(TL_SHARED_POS=share, TL_ADAPTIVE=adaptive, TMPDIR=str(scratch),
                          TRIPLELIGHT_SCRATCH_DIR=str(scratch))
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


def footprint(directory):
    # Count allocated blocks, not file lengths. Include final basenames
    # under db only as output. A temporary sibling is scratch even if it
    # will later be renamed into its final location.
    def transient(error):
        if not isinstance(error, (FileNotFoundError, NotADirectoryError)):
            raise error
    final, other = 0, 0
    seen = set()
    for folder, _, files, fd in os.fwalk(directory, follow_symlinks=False, onerror=transient):
        output = Path(folder) == directory / "db"
        for name in files:
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            except OSError as exc:
                transient(exc)
                continue
            key = info.st_dev, info.st_ino
            if not stat.S_ISREG(info.st_mode) or key in seen:
                continue
            seen.add(key)
            if output and name in FILES:
                final += 512 * info.st_blocks
            else:
                other += 512 * info.st_blocks
    return final, other


def monitor(directory, interval, finished):
    count = total = temp = 0
    while True:
        done = finished.wait(interval / 1000)
        output, scratch = footprint(directory)
        count += 1
        total, temp = max(total, output + scratch), max(temp, scratch)
        if done:
            return dict(sample_period_ms=interval, samples=count, peak_allocated_bytes=total,
                        peak_temporary_bytes=temp)


def logical_pos(path):
    """Commit to every directory entry and payload in logical frame order."""
    from contextlib import ExitStack
    from verify_frames import DIRECTORY, HEADER, Index
    with ExitStack() as stack:
        index = Index(path, stack)
        require(index.magic == b"RDFPOS06", "unexpected grouped POS format")
        digest = hash_bytes(index.data[:HEADER.size])
        for ordinal, offset in enumerate(index.offsets):
            entry = index.entry(ordinal)
            length = entry[-1] & 0xffffffff
            digest.update(DIRECTORY.pack(*entry))
            digest.update(index.data[offset:offset + length])
        return digest.hexdigest()


def receipts(arm, target):
    files = store_files(target, 4)
    if arm in ("balance", "unbuffered", "buffered"):
        files["pos"]["logical_sha256"] = logical_pos(target / "pos")
    return files


def build(args, directory, release, arm, *, io_blocks=False):
    binary = release / "triplelight"
    target = directory / "db"
    command = [binary, "build-disk", args.source, target, "--build-external",
               f"--parallel-load={args.builders}", f"--build-memory-mb={args.build_memory}"]
    done = threading.Event()
    with ThreadPoolExecutor(max_workers=1) as thread:
        observer = thread.submit(monitor, directory, args.interval, done)
        try:
            result = measure(arm, command, io_blocks=io_blocks)
        finally:
            done.set()
        result.update(observer.result())
    result["verify"] = measure(arm, [binary, "verify", target, f"--scratch={directory}"])
    files = receipts(arm, target)
    cardinalities = set()
    versions = {}
    for name in ("spo", "pso", "osp", "pos"):
        with (target / name).open("rb") as f:
            header = f.read(16)
        require(header[:6] in [b"RDFIDX", b"RDFPOS"], "unknown layout")
        versions[name] = header[:8].decode("ascii")
        cardinalities.add(int.from_bytes(header[8:], "little"))
    require(cardinalities == {args.expected_triples}, "wrong graph size")
    size = sum(v["bytes"] for v in files.values())
    result.update(files=files, formats=versions, store_bytes=size, bytes_per_triple=size / args.expected_triples,
                  triples_per_s=args.expected_triples / result["wall_s"])
    return result


def parity(ledger, name, files):
    require(ledger.setdefault(name, files) == files, "non-reproducible output")
    if "main" in ledger:
        baseline = ledger["main"]
        require(files["dictionary.unified"] == baseline["dictionary.unified"], "dictionary drift")
        if name in ("control", "packing_control", "packing", "codec"):
            require(baseline == files, "lossless arm changed files")
        if name in ("shared", "transpose", "sliced_plain"):
            for perm in ("spo", "pso", "osp"):
                require(baseline[perm] == files[perm], f"unexpected {perm} drift")
    for reference, family in [
        ("adaptive", ("codec_all",)), ("balance", ("unbuffered",)),
        ("direct", ("direct_coalesced",)),
        ("sliced", ("coalesced", "direct", "direct_coalesced")),
    ]:
        if name in family and reference in ledger:
            require(files == ledger[reference], f"{name} altered a byte-equivalent store")
    for measured, control in PROFILES.items():
        if measured in ledger and control in ledger:
            require(ledger[measured] == ledger[control], f"{measured} changed {control} output")
    if name == "buffered":
        require("unbuffered" in ledger, "missing immediate-flush control")
        ref = ledger["unbuffered"]
        require(all(files[k] == ref[k] for k in FILES[1:-1]), "grouping changed an unrelated file")
        require(all(files[k]["bytes"] == ref[k]["bytes"] for k in ("pos", "MANIFEST")),
                "grouping changed storage size")
        digest = files["pos"].get("logical_sha256")
        require(isinstance(digest, str) and len(bytes.fromhex(digest)) == 32
                and digest == ref["pos"].get("logical_sha256"), "grouping changed a logical frame")
    if "adaptive" in ledger and NAMES[name][2] == "all":
        for perm in ("spo", "pso", "osp"):
            require(ledger["adaptive"][perm] == files[perm], f"unexpected adaptive {perm} drift")


def resident_pages(fd):
    """Count file residency without mapping an entire relation at once.

    The cache observer inherits the worker's address-space ceiling.
    Keep only one page-aligned window mapped and count the short tail once.
    Sampling over multiple windows is not an atomic snapshot.
    """
    size = os.fstat(fd).st_size
    if not size:
        return 0
    mincore = ctypes.CDLL(None, use_errno=True).mincore
    mincore.argtypes = (ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_ubyte))
    mincore.restype = ctypes.c_int
    span = 16384 * mmap.PAGESIZE
    total = 0
    for offset in range(0, size, span):
        length = min(span, size - offset)
        pages = (length + mmap.PAGESIZE - 1) // mmap.PAGESIZE
        bits = (ctypes.c_ubyte * pages)()
        with mmap.mmap(fd, length, access=mmap.ACCESS_COPY, offset=offset) as view:
            address = ctypes.addressof(ctypes.c_char.from_buffer(view))
            if mincore(address, length, bits) != 0:
                error = ctypes.get_errno()
                raise OSError(error, os.strerror(error))
        total += sum(x & 1 for x in bits)
    if os.fstat(fd).st_size != size:
        raise ValueError("cache input changed during observation")
    return total


def evict(store):
    for name in FILES:
        with (store / name).open("rb") as f:
            os.fsync(f.fileno())
            os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
    pages = 0
    for name in FILES:
        with (store / name).open("rb") as f:
            pages += resident_pages(f.fileno())
    return pages * mmap.PAGESIZE


def process(pid):
    if pid is None:
        return {}
    root = Path("/proc") / str(pid)
    try:
        status = (root / "status").read_text().splitlines()
        peak = next(int(x.split()[1]) for x in status if x.startswith("VmHWM:"))
        io = (root / "io").read_text().splitlines()
        read = next(int(x.split()[1]) for x in io if x.startswith("read_bytes:"))
        return dict(hwm_bytes=peak * 1024, read_bytes=read)
    except (FileNotFoundError, ProcessLookupError, StopIteration):
        return {}


def drain(args, release, db, mode, text, tag, answers, emit, *, evict_pages=True):
    args.store = db
    command = release / EXECUTABLES[mode == "ids"]
    resident = evict(db) if evict_pages else None
    with session(mode, command, args) as worker:
        start = time.perf_counter_ns()
        worker.start()
        setup = time.perf_counter_ns() - start
        pid = worker.proc.pid
        seen = {}
        for attempt in range(args.runs + 1):
            sample, body = worker.ask(text.encode())
            sample.update(tag, mode=mode, repeat=attempt, startup_ns=setup, resident_bytes=resident,
                          **process(pid))
            if body is not None:
                key = hash_bytes(body).hexdigest()
                if key not in seen:
                    seen[key] = canonical(body, "ORDER BY" in text.upper())
                answer = seen[key]
                sample.update(bytes=len(body), typed=answer)
                if sample.get("id_rows", answer[0]) != answer[0] or answers.setdefault(tag["query"], answer) != answer:
                    sample["status"] = "mismatch"
            emit(sample)
            require(sample["status"] != "mismatch", "typed result changed")
            if worker.proc is None or worker.proc.pid != pid:
                break


def trial(args):
    boot = boot_id()
    # The ID worker is line-framed. Only join lines of the fixed synthetic
    # suite, whose literals and IRIs never contain a line break or comment.
    require(args.suite in ("synthetic:lubm", "synthetic:watdiv", "synthetic:bsbm"), "unknown suite")
    queries = [(k, " ".join(text.splitlines())) for k, text in load_queries(args.suite)]
    releases = {name: getattr(args, NAMES[name][0]) for name in args.arms}
    require(all(releases.values()), "missing release")
    require(len(set(args.arms)) == len(args.arms) and args.arms[0] == "main", "start with main")
    require(queries and len(dict(queries)) == len(queries), "missing or duplicated queries")
    args.output.mkdir()
    manifest = dict(format="layout-ablation-v1", boot=boot, kernel=platform.release(),
                    timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    source_sha256=sha256(args.source), triples=args.expected_triples,
                    releases={k: {exe: sha256(release / exe) for exe in EXECUTABLES}
                              for k, release in releases.items()},
                    policies={arm: NAMES[arm] for arm in args.arms},
                    settings={arm: settings(arm) for arm in args.arms}, frame_windows=args.frame_windows,
                    builds=list(schedule(args.arms, args.blocks)), query_blocks=args.query_blocks,
                    runs=args.runs, threads=int(os.environ["RAYON_NUM_THREADS"]), builders=args.builders,
                    cache_mib=args.cache_mb, memory_mib=args.memory_mb, build_mib=args.build_memory,
                    stats=False, max_bytes=args.max_bytes, max_rows=args.max_rows, timeout_s=args.timeout,
                    grace_s=args.grace, suite=args.suite,
                    query_sha256={k: hash_bytes(q.encode()).hexdigest() for k, q in queries})
    check_pair(manifest["releases"])
    (args.output / "setup.json").write_text(json.dumps(manifest, indent=2) + "\n")
    ledger, answers, snapshots = {}, {}, {}
    with tempfile.TemporaryDirectory(dir=args.work) as work, (args.output / "samples.jsonl").open("x") as log:
        def emit(sample):
            print(json.dumps(sample, separators=(",", ":")), file=log, flush=True)

        for i, (block, arm) in enumerate(manifest["builds"]):
            require(boot_id() == boot, "boot changed")
            print("build", i, arm, flush=True)
            directory = Path(work) / str(i)
            directory.mkdir()
            _, sharing, encoding = NAMES[arm]
            with controls(sharing, encoding, directory, settings(arm)["build"]):
                data = build(args, directory, releases[arm], arm)
            emit(dict(kind="build", block=block, arm=arm, **data))
            require(data["formats"] == formats(arm), f"{arm} built the wrong index version")
            parity(ledger, arm, data["files"])
            snapshots.setdefault(arm, directory / "db")
        for mode in ("ids", "http"):
            for block, arm in schedule(args.arms, args.query_blocks):
                require(boot_id() == boot, "boot changed")
                print(mode, block, arm, flush=True)
                for name, text in queries:
                    tag = dict(kind="query", block=block, arm=arm, query=name)
                    with controls("off", "off", work, settings(arm)["query"]):
                        drain(args, releases[arm], snapshots[arm], mode, text, tag, answers, emit)
        if args.frame_windows:
            checks = verify_samples(snapshots, args.frame_windows)
            (args.output / "frames.json").write_text(json.dumps(checks, indent=2) + "\n")
        for arm, db in snapshots.items():
            require(ledger[arm] == receipts(arm, db), "base changed during run")
    require(boot_id() == boot, "boot changed")
    require(manifest["source_sha256"] == sha256(args.source), "source changed")
    for arm, files in manifest["releases"].items():
        require(all(sha256(releases[arm] / name) == v for name, v in files.items()), "executable changed")
    complete = {p.name: sha256(p) for p in args.output.iterdir()}
    (args.output / "complete.json").write_text(json.dumps(complete, indent=2) + "\n")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("suite")
    p.add_argument("expected_triples", type=int)
    p.add_argument("output", type=Path)
    p.add_argument("--frame-windows", type=int, default=0, help="check two-frame windows after timing")
    for name in sorted({kind for kind, _, _ in NAMES.values()} | {"work"}):
        p.add_argument("--" + name, type=Path)
    p.add_argument("--arms", nargs="+", choices=NAMES, required=True)
    for field, default in [("builders", 4), ("blocks", 1), ("query-blocks", 1), ("interval", 25),
                           ("runs", 5), ("build-memory", 256), ("memory-mb", 2048), ("cache-mb", 6144),
                           ("timeout", 120), ("grace", 2), ("max-rows", 2000000), ("max-bytes", 512 << 20)]:
        p.add_argument("--" + field, type=int, default=default)
    a = p.parse_args()
    a.startup_timeout = 300
    require(min(a.runs, a.interval, a.blocks, a.builders) > 0 and min(a.frame_windows, a.query_blocks) >= 0, "bad trial settings")
    trial(a)


if __name__ == "__main__":
    main()
