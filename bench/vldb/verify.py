#!/usr/bin/env python3
r"""Run same-boot ABBA verification on immutable snapshots.

    python3 bench/vldb/verify.py ./target/release/triplelight report.json \
        --input /data/bsbm --input /data/lubm --scratch /disk/work

With one binary A uses ordinary verification and B uses --scratch.
To compare two builds on the same files, add --candidate.

    python3 bench/vldb/verify.py "$BASE" report.json --candidate "$NEW" \
        --input /data/runs --input /data/spill --scratch /disk/work

With two binaries A is the baseline and B is the candidate. Each mode runs
ABBA. The first half runs ordinary A B and scratch A B, then reverses the
whole sequence. Use --mode scratch or --mode ordinary to time only one mode.
Every process uses --cache-mb=128 by default.

Each input is hashed before and after its runs, warming the OS
cache outside timing. Choose an existing scratch parent outside all inputs
with space for 12 bytes per triple (24 for wide IDs) and a new report path.

On Linux /proc/<pid>/fd exposes the verifier's private unlinked scratch file.
Allocated-byte samples can miss short peaks. A null peak means unavailable
or unobserved, never a measured zero. Exit on the first failed check, keeping
the partial JSON with the failing child's status. No machine paths are saved.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import platform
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
        while block := stream.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def snapshot(directory):
    files = {}
    for path in sorted(directory.iterdir()):
        if path.is_symlink() or not path.is_file():
            raise ValueError("snapshot entries must be regular files")
        files[path.name] = {"bytes": path.stat().st_size, "sha256": sha256(path)}
    if "MANIFEST" not in files:
        raise ValueError("missing snapshot MANIFEST")
    return files


def scratch_usage(fds, work):
    """Count this run's scratch inodes, including already unlinked files."""
    seen = set()
    allocated = logical = 0
    for fd in fds.iterdir():
        try:
            target = Path(os.readlink(fd).removesuffix(" (deleted)"))
            if target.parent != work or not target.name.startswith(".triplelight-verify-"):
                continue
            info = fd.stat()
        except (FileNotFoundError, ProcessLookupError):
            continue
        key = info.st_dev, info.st_ino
        if stat.S_ISREG(info.st_mode) and key not in seen:
            seen.add(key)
            allocated += info.st_blocks * 512
            logical += info.st_size
    return bool(seen), allocated, logical


def sample_space(pid, work, done, interval_ms):
    samples = observed = peak = logical = 0
    status = "unavailable"
    if platform.system() == "Linux":
        fds = Path("/proc") / str(pid) / "fd"
        status = "unobserved"
        while not done.is_set():
            try:
                found, size, length = scratch_usage(fds, work)
            except (FileNotFoundError, ProcessLookupError):
                break
            except PermissionError:
                status = "restricted"
                break
            samples += 1
            if found:
                observed += 1
                peak = max(peak, size)
                logical = max(logical, length)
                status = "observed"
            done.wait(interval_ms / 1000)
    return dict(space_sampling=status, space_samples=samples, scratch_samples=observed,
                peak_sampled_allocated_bytes=peak if observed else None,
                peak_sampled_logical_bytes=logical if observed else None)


def schedule(args):
    if not args.candidate:
        return [(label, args.binary, "ordinary" if label == "A" else "scratch") for label in "ABBA"]
    modes = ("ordinary", "scratch") if args.mode == "both" else (args.mode,)
    builds = (("A", args.binary), ("B", args.candidate))
    forward = [(label, binary, mode) for mode in modes for label, binary in builds]
    return forward + forward[::-1]


def measure(args, directory, expected, label, binary, mode):
    work = Path(tempfile.mkdtemp(dir=args.scratch, prefix="verify-"))
    command = [binary, "verify", directory, f"--cache-mb={args.cache_mb}"]
    if mode == "scratch":
        command.append(f"--scratch={work}")
    done = threading.Event()
    try:
        with tempfile.TemporaryFile() as log, tempfile.TemporaryFile() as errors, ThreadPoolExecutor(max_workers=1) as pool:
            start = time.perf_counter_ns()
            with subprocess.Popen(command, stdout=log, stderr=errors) as child:
                try:
                    future = pool.submit(sample_space, child.pid, work, done, args.sample_space_ms)
                    _, status, usage = os.wait4(child.pid, 0)
                    child.returncode = os.waitstatus_to_exitcode(status)
                    wall = (time.perf_counter_ns() - start) / 1e9
                except BaseException:
                    child.kill()
                    raise
                finally:
                    done.set()
            log.seek(0)
            output = log.read()
            errors.seek(0)
            error_hash = hashlib.sha256(errors.read()).hexdigest()
            space = future.result()
        empty = not any(work.iterdir())
    finally:
        # Never recursively remove files from a failed invocation.
        if not any(work.iterdir()):
            work.rmdir()
    code = child.returncode
    rss = usage.ru_maxrss * (1 if platform.system() == "Darwin" else 1024)
    verified = code == 0 and output == expected
    return dict(label=label, mode=mode, exit_code=code, signal=-code if code < 0 else None,
                verified=verified, output_sha256=hashlib.sha256(output).hexdigest(), stderr_sha256=error_hash,
                scratch_empty=empty, wall_s=wall, user_s=usage.ru_utime, sys_s=usage.ru_stime,
                cpu_s=usage.ru_utime + usage.ru_stime, peak_rss_bytes=rss, **space)


def summarize(samples):
    medians = {
        label: {key: statistics.median(row[key] for row in samples if row["label"] == label)
                for key in ("wall_s", "cpu_s", "peak_rss_bytes")}
        for label in "AB"
    }
    return dict(medians=medians, speedup=medians["A"]["wall_s"] / medians["B"]["wall_s"])


def compare(args, directory, case, save):
    files = case["files"] = snapshot(directory)
    expected = ("snapshot verified\n" + "".join(
        f"{name} {info['bytes']} bytes\n" for name, info in files.items())).encode()
    samples = case["samples"] = []
    for label, binary, mode in schedule(args):
        row = measure(args, directory, expected, label, binary, mode)
        samples.append(row)
        save()
        if not row["verified"] or not row["scratch_empty"] or (mode == "ordinary" and row["scratch_samples"]):
            raise RuntimeError(f"{label} {mode} verification or scratch check failed, exit {row['exit_code']}")
        print(f"{case['name']} {label} {mode} {row['wall_s']:.3f} s", flush=True)
    case["input_unchanged"] = snapshot(directory) == files
    if not case["input_unchanged"]:
        raise RuntimeError("input changed during verification")
    if args.candidate:
        case["comparisons"] = {}
        for mode in dict.fromkeys(row["mode"] for row in samples):
            result = summarize([row for row in samples if row["mode"] == mode])
            case["comparisons"][mode] = result
            print(f"{case['name']} {mode} median speedup {result['speedup']:.3f}x", flush=True)
    else:
        case.update(summarize(samples))
        print(f"{case['name']} median speedup {case['speedup']:.3f}x", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("binary", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--candidate", type=Path, help="compare a second binary within each verification mode")
    parser.add_argument("--mode", choices=("ordinary", "scratch", "both"), default="both")
    parser.add_argument("--input", type=Path, action="append", required=True, metavar="BASE")
    parser.add_argument("--scratch", type=Path, required=True, metavar="DIR")
    parser.add_argument("--cache-mb", type=int, default=128)
    parser.add_argument("--sample-space-ms", type=int, default=50)
    args = parser.parse_args()
    if args.candidate:
        args.candidate = args.candidate.resolve(strict=True)
    elif args.mode != "both":
        parser.error("--mode ordinary or scratch requires --candidate")
    args.binary = args.binary.resolve(strict=True)
    args.scratch = args.scratch.resolve(strict=True)
    if not args.scratch.is_dir() or args.cache_mb < 1 or not 0 < args.sample_space_ms <= threading.TIMEOUT_MAX * 1000:
        parser.error("use an existing scratch directory, positive cache size and valid sampling interval")
    inputs = [path.resolve(strict=True) for path in args.input]
    if any(path.is_relative_to(base) for base in inputs for path in (args.output.resolve(), args.scratch)):
        parser.error("scratch and output must be outside the input snapshots")
    threads = os.environ.get("RAYON_NUM_THREADS", "")
    report = dict(complete=False, boot=boot_id(), binary_sha256=sha256(args.binary),
                  system=platform.system(), machine=platform.machine(), cpu_count=os.cpu_count(),
                  rayon_num_threads=int(threads) if threads.isdecimal() else None,
                  order="".join(label for label, _, _ in schedule(args)),
                  cache_mb=args.cache_mb, sample_space_ms=args.sample_space_ms, inputs=[])
    if args.candidate:
        report.update(candidate_sha256=sha256(args.candidate), labels={"A": "baseline", "B": "candidate"},
                      mode_order=[mode for _, _, mode in schedule(args)])
    else:
        report["modes"] = {"A": "ordinary", "B": "scratch"}
    with args.output.open("x", encoding="utf-8") as out:
        def save():
            out.seek(0)
            json.dump(report, out, indent=2)
            out.write("\n")
            out.truncate()
            out.flush()

        try:
            for directory in inputs:
                case = {"name": directory.name}
                report["inputs"].append(case)
                compare(args, directory, case, save)
                report["same_boot"] = boot_id() == report["boot"]
                report["same_binary"] = sha256(args.binary) == report["binary_sha256"]
                if args.candidate:
                    report["same_candidate"] = sha256(args.candidate) == report["candidate_sha256"]
                if not report["same_boot"] or not report["same_binary"] or not report.get("same_candidate", True):
                    raise RuntimeError("boot or binary changed")
            report["complete"] = True
        finally:
            save()


if __name__ == "__main__":
    main()
