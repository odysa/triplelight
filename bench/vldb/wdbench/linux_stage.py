"""Measure one foreground Linux HDT build or deep verify in a fresh systemd scope."""

from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import stat
import subprocess
import time


PUBLISHED = {"dictionary.unified", "MANIFEST", "spo", "pso", "pos", "osp", "values"}
BUILD_FLAGS = (
    "TL_BUILD_TRACE", "TL_CODED_SPO", "TL_VALUE_IDS", "TL_RADIX_PREFIX",
    "TL_ADAPTIVE", "TL_SHARED_POS", "TL_FAST_V5", "TL_POS_CALL_BYTES", "TL_TERM_PACK",
)
ROWS = 1253567798


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def disk(root, published=PUBLISHED, seen=None):
    """Named files visible to this sample, excluding the immutable HDT and logs."""
    sizes = dict(logical=0, allocated=0, temp=0, temp_allocated=0, files=0)
    for folder, _, files in os.walk(root):
        for name in files:
            path = Path(folder) / name
            try:
                info = path.stat()
            except FileNotFoundError:  # run merged between scandir and stat
                continue
            if seen is not None:
                seen.add((info.st_dev, info.st_ino))
            sizes["files"] += 1
            sizes["logical"] += info.st_size
            sizes["allocated"] += 512 * info.st_blocks
            if path.parent != root or name not in published:
                sizes["temp"] += info.st_size
                sizes["temp_allocated"] += 512 * info.st_blocks
    return sizes


def unlinked(fd_dir, root, seen):
    """Sample unlinked regular files under the canonical root in the direct child.

    The verifier unlinks its private file immediately and truncates it between
    oversized predicates. Its descriptor stays open through the comparison.
    A failed /proc scan is missing evidence, never an observed zero.
    """
    sizes = dict(logical=0, allocated=0, files=0)
    try:
        for fd in fd_dir.iterdir():
            try:
                target = os.readlink(fd)
                if not Path(target).is_relative_to(root):
                    continue
                info = fd.stat()
                if info.st_nlink or not stat.S_ISREG(info.st_mode) or os.readlink(fd) != target:
                    continue
            except (FileNotFoundError, ProcessLookupError):
                continue  # The child closed this descriptor during the scan.
            key = info.st_dev, info.st_ino
            if key in seen:
                continue  # Another fd, or named at the start of this sample.
            seen.add(key)
            sizes["files"] += 1
            sizes["logical"] += info.st_size
            sizes["allocated"] += 512 * info.st_blocks
    except OSError:
        return None
    return sizes


def unlinked_summary(samples, rows):
    """Align by named sample index. The final sample follows child exit.

    Combine contemporaneous sizes only. Summing independent peaks would
    overstate the high-water mark when files have disjoint lifetimes.
    """
    fields = {"logical": "logical", "allocated": "allocated", "temp": "logical",
              "temp_allocated": "allocated", "files": "files"}
    valid = [(named, row) for (_, named), row in zip(samples, rows, strict=True) if row is not None]
    result = dict(samples=rows, missed=len(rows) - len(valid), peak=None, peak_with_named=None)
    if len(valid) > 1:  # A terminal zero alone says nothing about the live child.
        result["peak"] = {k: max(row[k] for _, row in valid) for k in rows[-1]}
        result["peak_with_named"] = {
            k: max(named[k] + row[extra] for named, row in valid) for k, extra in fields.items()
        }
    return result


def cgroup():
    part = Path("/proc/self/cgroup").read_text().split("0::", 1)[1].splitlines()[0]
    cg = Path("/sys/fs/cgroup") / part.lstrip("/")
    return {
        name: (cg / name).read_text().strip()
        for name in (
            "memory.max",
            "memory.peak",
            "memory.events",
            "cpu.stat",
            "io.stat",
        )
        if (cg / name).is_file()
    }


def capture(cmd, root, interval, published=PUBLISHED, *, sample_unlinked=False):
    before = cgroup()
    boot = sha(Path("/proc/sys/kernel/random/boot_id"))
    if sample_unlinked:
        canonical = root.resolve()
        extra = []
    start = time.monotonic_ns()
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL)
    samples = []
    while True:
        seen = set() if sample_unlinked else None
        samples.append([time.monotonic_ns() - start, disk(root, published, seen)])
        if sample_unlinked:
            extra.append(unlinked(Path(f"/proc/{proc.pid}/fd"), canonical, seen))
        try:
            proc.wait(timeout=interval)
            break
        except subprocess.TimeoutExpired:
            pass
    runtime_ns = time.monotonic_ns() - start
    samples.append([runtime_ns, disk(root, published)])
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    result = dict(
        status=proc.returncode,
        wall_ns=runtime_ns,
        user_s=usage.ru_utime,
        system_s=usage.ru_stime,
        maxrss_bytes=usage.ru_maxrss * 1024,
        majflt=usage.ru_majflt,
        minflt=usage.ru_minflt,
        inblock=usage.ru_inblock,
        oublock=usage.ru_oublock,
        cgroup_before=before,
        cgroup_after=cgroup(),
        interval_s=interval,
        peak={k: max(row[k] for _, row in samples) for k in samples[0][1]},
        samples=samples,
        boot_sha256=boot,
    )
    if sample_unlinked:
        extra.append(dict(logical=0, allocated=0, files=0))
        result["unlinked"] = unlinked_summary(samples, extra)
    return result


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["build", "verify"])
    p.add_argument("--sample-unlinked", action="store_true",
                   help="also sample open, unlinked scratch from the direct child under /proc/PID/fd")
    for key in ("bin", "hdt", "store", "scratch", "receipt"):
        p.add_argument(key, type=Path)
    args = p.parse_args()
    if args.receipt.exists():
        p.error("new receipt path required")
    build = args.stage == "build"
    root = args.store if build else args.scratch
    if root.exists():
        p.error("fresh output directory required")
    if build:
        cmd = [
            args.bin / "triplelight-import-hdt",
            args.hdt,
            root,
            "1",
            str(ROWS),
            "--wdbench-13741626",
        ]
    else:
        root.mkdir()
        cmd = [
            args.bin / "triplelight",
            "verify",
            args.store,
            f"--scratch={root}",
            "--cache-mb=128",
        ]
    meta = dict(
        schema=1,
        stage=args.stage,
        sha256=sha(cmd[0]),
        command=[str(a).replace(str(Path.cwd()) + "/", "") for a in cmd],
        kernel=platform.release(),
        arch=platform.machine(),
        cpus=len(os.sched_getaffinity(0)),
        rayon=os.environ.get("RAYON_NUM_THREADS"),
        revision=(args.bin / "sha").read_text().strip(),
        started_ns=time.time_ns(),
    )
    if build:
        # Only record known writer switches. The importer inherits this environment.
        meta["build_env"] = {k: os.environ[k] for k in BUILD_FLAGS if k in os.environ}
    rec = capture(cmd, root, 0.25, PUBLISHED if build else (), sample_unlinked=args.sample_unlinked)
    if build and rec["status"] == 0:
        rec["triples_s"] = ROWS * 1e9 / rec["wall_ns"]
        # Keep hashing outside the timed stage. Bind each final file's size to
        # this receipt even when a later comparison uses only offline evidence.
        rec["published_bytes"] = {
            p.name: p.stat().st_size for p in sorted(root.iterdir()) if p.name in PUBLISHED and p.is_file()
        }
    with args.receipt.open("x") as f:
        json.dump(meta | rec, f, separators=(",", ":"))
        f.write("\n")
    return rec["status"]


if __name__ == "__main__":
    raise SystemExit(main())
