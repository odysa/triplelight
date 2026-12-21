#!/usr/bin/env python3
"""Compare two TripleLight executables on one boot. Build ABBA, then verify ABBA.

Each build gets a fresh directory. All four verifications use the last A store.
Input and store hashing happens outside timing and warms the filesystem cache.
Both revisions' verify commands use the native cache budget (one quarter of
detected physical RAM, 256 MiB if unknown). --low-memory limits builds only.
Optional space sampling includes temporary and output files. It may miss short
peaks and adds filesystem metadata traffic during the build.
--pipes compares four-worker regular files, serial pipes and an upgrade
from one to four workers on pipes. All stores must equal the file build.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import statistics
import subprocess
import tempfile
import threading
import time


def boot_id():
    if platform.system() == "Darwin":
        return subprocess.check_output(["sysctl", "-n", "kern.bootsessionuuid"], text=True).strip()
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def store_files(store, orders):
    if store.is_symlink():
        raise RuntimeError(f"unexpected snapshot symlink: {store}")
    names = {"MANIFEST", "dictionary.unified", "spo", "pso", "pos", "osp"}
    if orders == 6:
        names.update(("sop", "ops"))
    paths = sorted(store.iterdir())
    if {p.name for p in paths} != names or any(p.is_symlink() or not p.is_file() for p in paths):
        raise RuntimeError(f"unexpected snapshot files: {[p.name for p in paths]}")
    return {p.name: {"bytes": p.stat().st_size, "sha256": sha256(p)} for p in paths}


def shard_trace(output):
    rows = []
    for line in output.splitlines():
        match = re.fullmatch(r"\[dedup shard (\d+)\] triples=(\d+) local_ids=(\d+) "
                             r"slots=(\d+) lookback=(\d+) record_bytes_to_sort=(\d+)", line)
        if match:
            rows.append(dict(zip(("shard", "triples", "local_ids", "slots", "lookback",
                                  "record_bytes_to_sort"), map(int, match.groups()))))
    if not rows or sorted(x["shard"] for x in rows) != list(range(len(rows))):
        raise RuntimeError("missing or duplicate shard trace")
    return sorted(rows, key=lambda x: x["shard"])


def measure(label, command, stdin=None, *, io_blocks=False):
    # wait4 measures this child, including its threads. RUSAGE_CHILDREN would
    # report the highest RSS seen across previous builds as well.
    with tempfile.TemporaryFile() as log:
        start = time.perf_counter_ns()
        with subprocess.Popen(command, stdin=stdin, stdout=log, stderr=subprocess.STDOUT) as child:
            try:
                _, status, usage = os.wait4(child.pid, 0)
            except BaseException:
                child.kill()
                raise
            wall = (time.perf_counter_ns() - start) / 1e9
            child.returncode = os.waitstatus_to_exitcode(status)
        log.seek(0)
        output = log.read().decode(errors="replace")
    if child.returncode or (command[1] == "verify" and "snapshot verified" not in output.splitlines()):
        raise RuntimeError(f"{label} {command[1]} failed ({child.returncode}): {output[-2000:]}")
    rss = usage.ru_maxrss * (1 if platform.system() == "Darwin" else 1024)
    result = dict(label=label, wall_s=wall, cpu_s=usage.ru_utime + usage.ru_stime,
                  user_s=usage.ru_utime, sys_s=usage.ru_stime, peak_rss_bytes=rss)
    if io_blocks:
        result.update(in_blocks=usage.ru_inblock, out_blocks=usage.ru_oublock,
                      minor_faults=usage.ru_minflt, major_faults=usage.ru_majflt)
    if command[1] == "build-disk" and os.getenv("TRIPLELIGHT_DEDUP_TRACE"):
        result["shards"] = shard_trace(output)
    return result


def allocated_bytes(store):
    """Count allocated 512-byte blocks once per file or directory, as in du."""
    seen = set()

    def charge(info):
        key = info.st_dev, info.st_ino
        if key in seen:
            return 0
        seen.add(key)
        return info.st_blocks * 512

    def on_error(error):
        # Runs can be moved or removed while the directory is being scanned.
        if not isinstance(error, (FileNotFoundError, NotADirectoryError)):
            raise error

    total = 0
    try:
        for _, _, files, fd in os.fwalk(store, follow_symlinks=False, onerror=on_error):
            total += charge(os.fstat(fd))
            for name in files:
                try:
                    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    continue
                if stat.S_ISREG(info.st_mode):
                    total += charge(info)
    except FileNotFoundError:
        # The first sample may precede creation of the store itself.
        pass
    return total


def measure_build(label, command, store, sample_space_ms, stdin=None):
    if sample_space_ms is None:
        return measure(label, command, stdin)
    finished = threading.Event()

    def sample():
        count = peak = 0
        while True:
            final = finished.wait(sample_space_ms / 1000)
            peak = max(peak, allocated_bytes(store))
            count += 1
            if final:
                return dict(sample_space_ms=sample_space_ms, space_samples=count,
                            peak_sampled_allocated_bytes=peak)

    # Blocking wait4 still determines wall time. Include a final scan after
    # exit even when the entire build takes less than one sampling interval.
    with ThreadPoolExecutor(max_workers=1) as pool:
        space = pool.submit(sample)
        try:
            result = measure(label, command, stdin)
        finally:
            finished.set()
        result.update(space.result())
        return result


def pipe_build(label, binary, source, store, flags, sample_space_ms):
    # Start the byte pump outside the timer. The wall clock covers any
    # subsequent waits for input. CPU and RSS describe the builder alone.
    with subprocess.Popen(["cat", str(source.resolve())], stdout=subprocess.PIPE) as pump:
        with pump.stdout:
            sample = measure_build(label, [binary, "build-disk", "/dev/stdin", store, *flags],
                                   store, sample_space_ms, pump.stdout)
        if pump.wait():
            raise RuntimeError("incomplete pipe input")
        return sample


def compare(bins, source, work, orders, budget, reference, result, save,
            sample_space_ms=None, workers=None, pipe_workers=None):
    flags = ["--build-external", f"--orders={orders}"]
    if budget:
        flags.append(f"--build-memory-mb={budget}")
    if workers:
        flags.append(f"--parallel-load={workers}")
    result.update(build_flags=flags, build=[], verify=[], median_wall_s={})
    for index, label in enumerate("ABBA"):
        store = work / f"build-{index}"
        if pipe_workers:
            count = pipe_workers[label]
            sample = pipe_build(label, bins[label], source, store,
                                [*flags, f"--parallel-load={count}"], sample_space_ms)
            sample["pipe_workers"] = count
        else:
            sample = measure_build(label, [bins[label], "build-disk", source, store, *flags],
                                   store, sample_space_ms)
        files = store_files(store, orders)
        if reference is None:
            reference = files
        if files != reference:
            changed = sorted(k for k in files if files[k] != reference[k])
            raise RuntimeError(f"{source.name} {label} build {index} differs in {changed}")
        # The shared file receipt applies only to samples admitted by the equality check.
        result["files"] = reference
        result["build"].append(sample)
        print(label, "build", f"{sample['wall_s']:.3f}s", flush=True)
        save()
        if index != 3:
            shutil.rmtree(store)
    # The last build is A. Check its contents before and after the read-only trials.
    for label in "ABBA":
        sample = measure(label, [bins[label], "verify", store])
        result["verify"].append(sample)
        print(label, "verify", f"{sample['wall_s']:.3f}s", flush=True)
        save()
    if store_files(store, orders) != reference:
        raise RuntimeError(f"{source.name} changed during verification")
    shutil.rmtree(store)
    for phase in ("build", "verify"):
        a, b = [statistics.median(s["wall_s"] for s in result[phase] if s["label"] == tag)
                for tag in "AB"]
        result["median_wall_s"][phase] = {"A": a, "B": b, "speedup": a / b}
        print(f"{phase} median A={a:.3f}s B={b:.3f}s speedup={a/b:.3f}x", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("inputs", type=Path, help="one .nt file or a directory of generated suites")
    parser.add_argument("output", type=Path, help="JSON report. Temporary stores use the same filesystem")
    parser.add_argument("--six-orders", action="store_true", help="also measure the six-order layout")
    parser.add_argument("--sample-space-ms", type=int, metavar="N",
                        help="sample allocated build directory bytes every N milliseconds and at exit")
    parser.add_argument("--low-memory", type=int, metavar="MIB", nargs="?", const=128,
                        help="also repeat four-order builds with a smaller advisory budget (default 128 MiB)")
    parser.add_argument("--pressure", action="store_true", help="run the three build_pressure.py inputs instead")
    parser.add_argument("--pipes", action="store_true", help="compare regular input with Unix pipes")
    args = parser.parse_args()
    if args.pipes and (args.pressure or args.low_memory or not Path("/dev/stdin").exists()):
        parser.error("--pipes uses /dev/stdin and its own worker and memory settings")
    if args.sample_space_ms is not None and not 0 < args.sample_space_ms <= threading.TIMEOUT_MAX * 1000:
        parser.error("--sample-space-ms requires a positive supported interval")
    if args.low_memory is not None and args.low_memory <= 0:
        parser.error("build memory must be positive")
    bins = {"A": args.baseline.resolve(), "B": args.candidate.resolve()}
    # (Rayon threads, parser workers, advisory MiB, explicit hint MiB)
    pressure = {"high-cardinality": (4, 4, 65, None), "seeded": (2, 2, 128, 1), "auto": (4, 8, 8192, None)}
    if args.pressure and (args.six_orders or args.low_memory):
        parser.error("--pressure fixes the layout and memory per input")
    names = pressure if args.pressure else ("bsbm", "lubm", "watdiv")
    if args.inputs.is_file():
        if args.pressure or args.inputs.suffix != ".nt":
            parser.error("provide one .nt file or a directory for the whole suite")
        inputs = {args.inputs.stem: args.inputs}
    else:
        inputs = {name: args.inputs / f"{name}.nt" for name in names}
    if args.output.resolve() in [p.resolve() for p in (*bins.values(), *inputs.values())]:
        parser.error("output must differ from the inputs and binaries")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    report = dict(
        complete=False, timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        boot=boot_id(), kernel=platform.release(), machine=platform.machine(),
        cpus=len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count(),
        environment={k: os.getenv(k) for k in ("RAYON_NUM_THREADS", "TRIPLELIGHT_DEDUP_TERMS",
                                                "TRIPLELIGHT_DEDUP_MAP_MB")},
        sequence="ABBA", verify_store="last A", verify_cache="native default (RAM/4, 256 MiB if unknown)",
        binary_sha256={k: sha256(p) for k, p in bins.items()},
        input_sha256={k: sha256(p) for k, p in inputs.items()},
        input_bytes={k: p.stat().st_size for k, p in inputs.items()}, suites={},
    )
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        work = Path(tmp)

        def save():
            partial = work / "report.json"
            partial.write_text(json.dumps(report, indent=2) + "\n")
            partial.replace(args.output)

        save()
        cases = [("four", 4, None)]
        if args.low_memory:
            cases.append(("low_memory", 4, args.low_memory))
        if args.six_orders:
            cases.append(("six", 6, None))
        for suite, source in inputs.items():
            runs = report["suites"][suite] = {}
            if args.pressure:
                threads, workers, budget, hint = pressure[suite]
                os.environ.update(RAYON_NUM_THREADS=str(threads), TRIPLELIGHT_DEDUP_TRACE="1")
                os.environ.pop("TRIPLELIGHT_DEDUP_TERMS", None)
                os.environ.pop("TRIPLELIGHT_DEDUP_MAP_MB", None)
                if hint is not None:
                    os.environ["TRIPLELIGHT_DEDUP_MAP_MB"] = str(hint)
                result = runs["pressure"] = dict(threads=threads, hint_mib=hint, trace=True)
                print(suite, "pressure", flush=True)
                compare(bins, source, work, 4, budget, None, result, save, args.sample_space_ms, workers)
                continue
            for name, orders, budget in cases:
                if args.pipes:
                    os.environ["TRIPLELIGHT_DEDUP_TRACE"] = "1"
                    control = runs[name] = dict(trace=True, input="regular")
                    compare(bins, source, work, orders, budget, None, control, save,
                            args.sample_space_ms, workers=4)
                    for count in (1, 4):
                        label = f"{name}_pipe_{count}"
                        print(suite, label, flush=True)
                        piped = runs[label] = dict(trace=True, input="pipe")
                        compare(bins, source, work, orders, budget, control["files"], piped, save,
                                args.sample_space_ms, pipe_workers={"A": 1, "B": count})
                    continue
                print(suite, name, flush=True)
                reference = runs["four"]["files"] if budget else None
                runs[name] = {}
                compare(bins, source, work, orders, budget, reference, runs[name], save, args.sample_space_ms)
        if (boot_id() != report["boot"]
                or {k: sha256(p) for k, p in bins.items()} != report["binary_sha256"]
                or {k: sha256(p) for k, p in inputs.items()} != report["input_sha256"]):
            raise RuntimeError("boot, executable or input changed during comparison")
        report["complete"] = True
        save()


if __name__ == "__main__":
    main()
