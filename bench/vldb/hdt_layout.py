#!/usr/bin/env python3
"""One serial, disposable WDBench import and deep validation per invocation.

The production snapshot is opened read-only for independent ordinal checks.
New stores survive the command for subsequent paired query experiments.
"""
import argparse
import gzip
import json
import mmap
import os
from pathlib import Path
import platform
import shutil
import signal
import stat
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from layout_trials import FILES, NAMES, evict, formats, resident_pages
from storage import boot_id, sha256, store_files

HERE = Path(__file__).resolve().parent
TRIPLES = 1_253_567_798
REFERENCE = "6dba55f253a8fb23b1c81c0dde2050990ecae31d50756dab6e30b28be495d202"
DICTIONARY = "6730756e37e9a648661c884413ff0d24a26ef4805c12797bf3922105c1ab9d5b"
ARMS = ("control", "combined", "adaptive", "shared")
COLUMNS = ("elapsed_ns", "published", "scratch", "unlinked", "all", "free", "rss", "io_read", "io_write")
LOW_SPACE = 1 << 30


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def save(path, data):
    tmp = path.with_suffix(".next")
    with tmp.open("x") as dest:
        json.dump(data, dest, indent=2)
        dest.write("\n")
    tmp.replace(path)


def env_for(arm):
    _, projection, coding = NAMES[arm]
    flags = dict(RAYON_NUM_THREADS="4", TL_FAST_V5="0")
    if projection != "off":
        flags["TL_SHARED_POS"] = projection
    if coding != "off":
        flags["TL_ADAPTIVE"] = coding
    return flags


def disk_usage(folder, store, pid):
    """Approximate live physical bytes. Count each inode once, including deleted-open temporaries."""
    pending = [folder]
    seen = set()
    sizes = [0, 0, 0]
    while pending:
        current = pending.pop()
        try:
            entries = list(os.scandir(current))
        except FileNotFoundError:
            continue
        for entry in entries:
            try:
                info = entry.stat(follow_symlinks=False)
            except FileNotFoundError:
                continue
            if stat.S_ISDIR(info.st_mode):
                pending.append(current / entry.name)
                continue
            require(stat.S_ISREG(info.st_mode), "unexpected file under disposable build root")
            key = info.st_dev, info.st_ino
            if key not in seen:
                seen.add(key)
                output = current == store and entry.name in FILES
                sizes[0 if output else 1] += info.st_blocks * 512
    if pid is not None:
        prefix = str(folder.resolve()) + "/"
        try:
            for link in Path(f"/proc/{pid}/fd").iterdir():
                try:
                    if not os.readlink(link).startswith(prefix):
                        continue
                    info = link.stat()
                    key = info.st_dev, info.st_ino
                    if not info.st_nlink and stat.S_ISREG(info.st_mode) and key not in seen:
                        seen.add(key)
                        sizes[2] += info.st_blocks * 512
                except FileNotFoundError:
                    continue
        except (FileNotFoundError, ProcessLookupError):
            pass
    return sizes


def counters(pid):
    try:
        resident = int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * mmap.PAGESIZE
        io = dict(line.split(": ") for line in Path(f"/proc/{pid}/io").read_text().splitlines())
        return resident, int(io["read_bytes"]), int(io["write_bytes"])
    except (FileNotFoundError, ProcessLookupError):
        return 0, 0, 0


class Peaks:
    def __init__(self):
        self.maxima = dict.fromkeys(COLUMNS[1:], 0)
        self.scratch = self.count = self.last = self.gap = 0
        self.minimum_free = None

    def observe(self, row):
        require(len(row) == len(COLUMNS) and all(type(x) is int and x >= 0 for x in row), "sample")
        now, output, temp, gone, total, free = row[:6]
        require(now >= self.last and total == output + temp + gone, "sample accounting")
        self.count += 1
        self.scratch = max(self.scratch, temp + gone)
        self.minimum_free = free if self.minimum_free is None else min(self.minimum_free, free)
        self.gap = max(self.gap, now - self.last)
        self.last = now
        for label, value in zip(COLUMNS[1:], row[1:]):
            self.maxima[label] = max(self.maxima[label], value)

    def report(self):
        require(self.count, "empty ledger")
        return dict(samples=self.count, max_gap_ns=self.gap, max_allocated=self.maxima["all"],
                    max_output=self.maxima["published"], max_temporary=self.scratch,
                    max_unlinked=self.maxima["unlinked"], min_free=self.minimum_free,
                    max_sampled_rss=self.maxima["rss"], last_sample_ns=self.last,
                    observed_read=self.maxima["io_read"], observed_write=self.maxima["io_write"])


def measure(command, env, folder, store, output, phase, interval=0.1, low=LOW_SPACE):
    """wait4 measures this process including its threads. Stop the child if disk headroom vanishes."""
    finished = threading.Event()
    aborted = threading.Event()
    series = output / f"{phase}.jsonl.gz"
    log = output / f"{phase}.log"

    def stop(pid):
        # The parent uses WNOWAIT until we have joined this thread. A
        # numeric PID cannot be recycled between observation and signal.
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass

    def monitor(child, start):
        peaks = Peaks()
        try:
            with gzip.open(series, "xt", compresslevel=1) as stream:
                while True:
                    last = finished.is_set()
                    pid = None if last else child.pid
                    sizes = disk_usage(folder, store, pid)
                    free = shutil.disk_usage(folder).free
                    usage = (0, 0, 0) if last else counters(pid)
                    row = [time.monotonic_ns() - start, *sizes, sum(sizes), free, *usage]
                    peaks.observe(row)
                    stream.write(json.dumps(row, separators=(",", ":")) + "\n")
                    if last:
                        break
                    if free < low and not finished.is_set():
                        aborted.set()
                        stop(child.pid)
                    finished.wait(interval)
            return peaks.report()
        except BaseException:
            if not finished.is_set():
                stop(child.pid)
            raise

    with log.open("xb") as f, ThreadPoolExecutor(max_workers=1) as pool:
        start = time.monotonic_ns()
        with subprocess.Popen(command, env=env, stdout=f, stderr=subprocess.STDOUT) as child:
            capture = pool.submit(monitor, child, start)
            try:
                os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT)
                wall = time.monotonic_ns() - start
            except BaseException:
                stop(child.pid)
                raise
            finally:
                finished.set()
                try:
                    summary = capture.result()
                finally:
                    _, status, usage = os.wait4(child.pid, 0)
                    child.returncode = os.waitstatus_to_exitcode(status)
    return dict(status=child.returncode, wall_ns=wall, user_s=usage.ru_utime, sys_s=usage.ru_stime,
                peak_rss=usage.ru_maxrss * (1 if platform.system() == "Darwin" else 1024),
                low_space=aborted.is_set(), sample_interval_ms=round(1000 * interval),
                log_sha256=sha256(log), samples_sha256=sha256(series), **summary)


def pos_traffic(path):
    """One miss per POS frame. Read requests exclude directories and caches."""
    import struct
    from verify_frames import BLOCK, DIRECTORY, HEADER, REFERENCE as donor
    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        magic, rows, width = HEADER.unpack_from(data)
        require(width == BLOCK and magic in (b"RDFIDX05", b"RDFIDX06", b"RDFPOS01", b"RDFPOS02"),
                "unsupported POS traffic model")
        frames = (rows + BLOCK - 1) // BLOCK
        start = len(data) - frames * DIRECTORY.size - 32
        cursor = HEADER.size
        calls = size = decoded = borrowed = 0
        length = struct.Struct("<Q")
        projected = magic.startswith(b"RDFPOS")
        maximum = 27 + 24 * BLOCK
        for i in range(frames):
            packed, = length.unpack_from(data, start + (i + 1) * DIRECTORY.size - length.size)
            rank, n = divmod(packed, 1 << 32) if projected else (i, packed)
            require(rank < frames and cursor + n <= start, "invalid POS extent")
            if projected and n == donor.size:
                count = min(BLOCK, rows - rank * BLOCK)
                offset, skip, last, left, _, right, crc = donor.unpack_from(data, cursor)
                split = skip + count > BLOCK
                require(offset >= HEADER.size and skip + count <= split * BLOCK + last + 1
                        and 27 <= left <= maximum
                        and (27 <= right <= maximum if split else right == crc == 0), "invalid OSP extent")
                calls += 1
                size += left + right
                decoded += 1 + split
                borrowed += count
            else:
                require(27 <= n <= maximum, "invalid inline POS length")
            cursor += n
        require(cursor == start, "incomplete POS payload")
        return dict(frames=frames, pos_bytes=start - HEADER.size, osp_calls=calls, osp_bytes=size,
                    osp_frame_decodes=decoded, borrowed_rows=borrowed)


def cool(probe):
    observations = []
    for _ in range(3):
        observations.append(probe())
        if observations[-1] == 0:
            break
    return observations


def inventory(store, arm):
    files = store_files(store, 4)
    require(files["dictionary.unified"]["sha256"] == DICTIONARY, "dictionary change")
    if arm == "control":
        require(files["MANIFEST"]["sha256"] == REFERENCE, "control drift")
    for name, magic in formats(arm).items():
        with (store / name).open("rb") as src:
            actual = src.read(8).decode("ascii")
        files[name]["magic"] = actual
        require(actual == magic, "actual order encoding " + name + " " + actual)
    return files


def run(args, report):
    require(platform.system() == "Linux", "requires Linux procfs and page eviction")
    require(args.arm in ARMS, "layout")
    output = args.output
    folder = output / "data"
    store = folder / "store"
    scratch = folder / "scratch"
    folder.mkdir()
    scratch.mkdir()
    variant = HERE / "wdbench/variant.json"
    dataset = json.loads(variant.read_text())
    require(dataset["variant"] == "derived-55-v1" and dataset["expected_triples"] == TRIPLES, "dataset")
    require(args.source.is_file() and sha256(args.source) == dataset["hdt_sha256"], "source")
    require(sha256(args.reference / "MANIFEST") == REFERENCE, "reference")
    require(shutil.disk_usage(folder).free > 58_000_000_000, "insufficient space before build")
    build = args.bin / "triplelight-import-hdt"
    verify = args.bin / "triplelight"
    settings = env_for(args.arm)
    report.update(variant=dataset["variant"], variant_sha256=sha256(variant), triples=TRIPLES,
                  source_sha256=dataset["hdt_sha256"], original=REFERENCE,
                  binaries={x.name: sha256(x) for x in [build, verify]}, build_env=settings,
                  workers=1, verify_cache_mib=128, sampling_columns=COLUMNS)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_"))}
    env.update(TMPDIR=str(scratch.resolve()), RAYON_NUM_THREADS="4")
    with args.source.open("rb") as source:
        def evict_source():
            os.posix_fadvise(source.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            return resident_pages(source.fileno()) * mmap.PAGESIZE

        report["source_resident"] = cool(evict_source)
    receipt = output / "receipt.json"
    save(receipt, report)
    report["build"] = measure(
        [build, args.source, store, "1", str(TRIPLES), "--wdbench-13741626"],
        env | settings, folder, store, output, "build")
    save(receipt, report)
    require(report["build"]["status"] == 0, "import failed")
    report["files"] = inventory(store, args.arm)
    report["bytes"] = sum(entry["bytes"] for entry in report["files"].values())
    report["pos_traffic"] = pos_traffic(store / "pos")
    report["verify_resident"] = cool(lambda: evict(store))
    save(receipt, report)
    report["verify"] = measure([verify, "verify", store, f"--scratch={scratch}", "--cache-mb=128"],
                               env, folder, store, output, "verify")
    save(receipt, report)
    require(report["verify"]["status"] == 0 and
            b"snapshot verified" in (output / "verify.log").read_bytes().splitlines(), "deep check failed")
    from verify_frames import compare
    selection = dict(prefix=None, samples=512, width=2, seed=44)
    report["ordinal_selection"] = selection
    report["orders"] = [compare(args.reference, store, order, selection) for order in FILES[2:]]
    require(all(x["rows"] == TRIPLES for x in report["orders"]), "unexpected row count")
    require(sha256(store / "MANIFEST") == report["files"]["MANIFEST"]["sha256"], "output drift")
    require(sha256(args.reference / "MANIFEST") == REFERENCE and boot_id() == report["boot"], "context changed")
    report["complete"] = True


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("arm", choices=ARMS)
    for field in ("bin", "source", "reference", "output"):
        p.add_argument(field, type=Path)
    args = p.parse_args()
    args.output.mkdir()
    report = dict(format="wdbench-hdt-layout-v1", arm=args.arm, boot=boot_id(), kernel=platform.release(),
                  start_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), complete=False)
    try:
        run(args, report)
    finally:
        save(args.output / "receipt.json", report)


if __name__ == "__main__":
    main()
