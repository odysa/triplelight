#!/usr/bin/env python3
"""One private, guarded WDBench HDT build OR a separate native verification."""

import argparse
from contextlib import suppress
import json
import os
from pathlib import Path
import select
import signal
import stat
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import recover as ref  # noqa: E402

FORMAT = "slimhdt-326-v1"
GIB = 1 << 30
RESERVE = 8 * GIB
WATCH_S = 0.05
TERMS = 364_803_889
HDT_BYTES = 13_455_782_866
HDT_SHA = "d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f"
MAPPING_SHA = "27ca309319c4a0b099924f1a90e5c41442b5a8a3472235718bd34eac270f443f"
GRAPH = "derived-55-v1"
NOTICES = (
    b"derived WDBench 13741626: 1 language tag and 54 IRI substitutions",
    b"Domains { shared: 33580954, subjects: 92498623, predicates: 8604, objects: 305877616 }",
    b"825288511 predicate groups, 1253567798 triples",
)
STOP = []


def encode(obj):
    return (
        json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    )


def save(path, obj):
    with path.open("x", encoding="ascii") as out:
        out.write(encode(obj))
        out.flush()
        os.fsync(out.fileno())


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def estimate(free):
    """Reference-size capacity model in bytes. Variable-width term volumes are conditional."""
    raw = 12 * ref.ROWS
    base = sum(ref.SIZES.values())
    capacity = (128 << 20) // 12
    runs = (ref.ROWS + capacity - 1) // capacity
    run_B = 12 * ((ref.ROWS + runs - 1) // runs)
    emit = base + 2 * raw
    merge = base - ref.SIZES["osp"] + 2 * raw + 32 * run_B
    room = free - RESERVE
    build = max(emit, merge)
    return dict(
        reference_B=base,
        raw_B=raw,
        run_count=runs,
        balanced_run_B=run_B,
        permutation_merge_B=merge,
        permutation_emit_B=emit,
        estimated_build_B=build,
        historical_attempt=dict(
            total_allocated_B=56_356_270_080,
            temporary_allocated_B=38_439_272_448,
            status="exit 0, incomplete receipt due to missing process IO",
        ),
        translation_ram_B=8 * (TERMS + (TERMS + 63) // 64),
        verify_scratch_B=raw,
        verify_with_snapshot_B=base + raw,
        free_B=free,
        reserve_B=RESERVE,
        build_start_required_B=build + RESERVE,
        verify_start_required_B=raw + RESERVE,
        projected_free_after_build_peak_B=free - build,
        term_sort_and_stage_mean_limit_B=(room - 30 * TERMS - 16) / (2 * TERMS),
        term_stage_raw_publish_mean_limit_B=(
            room - raw - ref.SIZES["dictionary.unified"] - 16 * TERMS - 16
        )
        / TERMS,
    )


def available(path):
    fs = os.statvfs(path)
    return fs.f_bavail * fs.f_frsize


def metadata(path):
    s = path.stat()
    return dict(
        path=str(path),
        bytes=s.st_size,
        device=s.st_dev,
        inode=s.st_ino,
        mtime_ns=s.st_mtime_ns,
        ctime_ns=s.st_ctime_ns,
    )


def optional_text(path):
    try:
        return path.read_text().strip()
    except OSError:
        return None


def cgroup():
    entry = optional_text(Path("/proc/self/cgroup"))
    if not entry:
        return None
    line = next(
        (line[3:] for line in entry.splitlines() if line.startswith("0::/")), None
    )
    if line is None or ".." in Path(line).parts:
        return None
    directory = Path("/sys/fs/cgroup") / line.lstrip("/")
    fields = (
        "memory.max",
        "memory.swap.max",
        "memory.oom.group",
        "memory.current",
        "memory.peak",
        "memory.events",
        "memory.events.local",
        "cpu.stat",
        "io.stat",
        "cpuset.cpus.effective",
    )
    return dict(
        path=line, **{field: optional_text(directory / field) for field in fields}
    )


def host():
    boot = Path("/proc/sys/kernel/random/boot_id")
    return dict(
        sys=sys.platform,
        release=os.uname().release,
        machine=os.uname().machine,
        affinity=sorted(os.sched_getaffinity(0))
        if hasattr(os, "sched_getaffinity")
        else None,
        boot_sha256=ref.digest(boot) if boot.is_file() else None,
        clock=time.get_clock_info("monotonic").implementation,
        python=sys.version,
        cgroup=cgroup(),
    )


def process_metrics(pid):
    result = dict(rss_B=None, read_bytes=None, write_bytes=None)
    proc = Path("/proc") / str(pid)
    for line in (optional_text(proc / "status") or "").splitlines():
        if line.startswith("VmRSS:"):
            result["rss_B"] = int(line.split()[1]) * 1024
    for line in (optional_text(proc / "io") or "").splitlines():
        key, _, value = line.partition(":")
        if key in ("read_bytes", "write_bytes"):
            result[key] = int(value)
    return result


def inventory(work, pid=None):
    """Named files under the private workspace plus unlinked regular files of the worker."""
    files = {}
    record = {}
    stack = [work]
    races = 0
    while stack:
        root = stack.pop()
        try:
            with os.scandir(root) as entries:
                for entry in entries:
                    try:
                        st = entry.stat(follow_symlinks=False)
                    except FileNotFoundError:
                        races += 1
                        continue
                    if stat.S_ISDIR(st.st_mode):
                        stack.append(Path(entry.path))
                    elif stat.S_ISREG(st.st_mode):
                        key = st.st_dev, st.st_ino
                        final = root == work / "snapshot" and entry.name in ref.PINS
                        kind = "output" if final else "named"
                        if final or key not in files:
                            files[key] = (kind, st.st_size, st.st_blocks * 512)
                        if final or entry.name in (".triples.raw", "dictionary"):
                            record[entry.name] = st.st_size
        except FileNotFoundError:
            races += 1
    open_ok = None
    if pid:
        try:
            dev = work.stat().st_dev
            with os.scandir(f"/proc/{pid}/fd") as descriptors:
                open_ok = True
                for fd in descriptors:
                    try:
                        st = fd.stat(follow_symlinks=True)
                    except FileNotFoundError:
                        races += 1
                        continue
                    if (
                        st.st_nlink == 0
                        and stat.S_ISREG(st.st_mode)
                        and st.st_dev == dev
                    ):
                        files.setdefault(
                            (dev, st.st_ino),
                            ("unlinked", st.st_size, st.st_blocks * 512),
                        )
        except OSError:
            open_ok = False
    totals = {}
    for idx, unit in enumerate(("logical_B", "allocated_B"), 1):
        for kind in ("output", "named", "unlinked"):
            totals[f"{kind}_{unit}"] = sum(
                v[idx] for v in files.values() if v[0] == kind
            )
        totals[f"scratch_{unit}"] = totals[f"named_{unit}"] + totals[f"unlinked_{unit}"]
        totals[f"total_{unit}"] = totals[f"scratch_{unit}"] + totals[f"output_{unit}"]
    return dict(
        **totals,
        observed_files=len(files),
        useful_logical_B=record,
        vanished=races,
        fd_scan=open_ok,
    )


def kill_group(pid):
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


class Guard:
    """A separate free-space poll continues even if a recursive inventory stalls."""

    def __init__(self, root, child, start, timeout, preflight):
        self.root = root
        self.child = child
        self.deadline = start + timeout * 1_000_000_000
        self.prev = start
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.row = dict(polls=0, max_gap_ns=0, min_free_B=preflight, reason=None)
        self.thread = threading.Thread(
            target=self.watch, name="free-space", daemon=True
        )

    def abort(self, reason):
        # Serialise group signalling with the only reaper to avoid PID reuse.
        with self.lock:
            self.row["reason"] = self.row["reason"] or reason
            if self.child.returncode is None and "kill_ns" not in self.row:
                self.row["kill_ns"] = time.monotonic_ns()
                try:
                    kill_group(self.child.pid)
                except PermissionError as exc:
                    # Darwin returns EPERM for a zombie-only group. In all cases
                    # retain the error and try the unreaped leader directly.
                    self.row["group_error"] = repr(exc)
                    with suppress(ProcessLookupError):
                        os.kill(self.child.pid, signal.SIGKILL)

    def watch(self):
        try:
            while not self.stop.is_set():
                free = available(self.root)
                now = time.monotonic_ns()
                self.row["polls"] += 1
                self.row["max_gap_ns"] = max(self.row["max_gap_ns"], now - self.prev)
                self.prev = now
                self.row["min_free_B"] = min(self.row["min_free_B"], free)
                if free < RESERVE:
                    self.abort("disk_guard")
                    return
                if STOP or now >= self.deadline:
                    self.abort("interrupted" if STOP else "timeout")
                    return
                self.stop.wait(WATCH_S)
        except BaseException as exc:
            self.row["error"] = repr(exc)
            self.abort("guard_error")

    def reap(self, flags):
        with self.lock:
            pid, status, usage = os.wait4(self.child.pid, flags)
            if not pid:
                return None
            self.child.returncode = os.waitstatus_to_exitcode(status)
            return status, usage, time.monotonic_ns()


def observe(root, child, guard, start, sample_ms, log, row):
    interval = sample_ms * 1_000_000
    last = due = start
    pidfd = None
    if hasattr(os, "pidfd_open"):
        with suppress(OSError):
            pidfd = os.pidfd_open(child.pid)
    row["wait_method"] = "pidfd" if pidfd is not None else "poll_5ms"
    try:
        while True:
            status = guard.reap(os.WNOHANG)
            if status:
                row["max_gap_ns"] = max(row["max_gap_ns"], status[2] - last)
                return status
            now = time.monotonic_ns()
            if now >= due:
                free = available(root)
                if free < RESERVE:
                    guard.abort("disk_guard")
                shot = inventory(root / "work", child.pid)
                sample = dict(
                    at_ns=now - start, free_B=free, **shot, **process_metrics(child.pid)
                )
                log.write(encode(sample))
                log.flush()
                row["max_gap_ns"] = max(row["max_gap_ns"], now - last)
                row["samples"] += 1
                row["vanished"] += shot["vanished"]
                row["fd_unavailable"] += int(shot["fd_scan"] is False)
                row["min_free_B"] = min(row["min_free_B"], free)
                for key, val in shot.items():
                    if key.endswith("_B") and isinstance(val, int):
                        row["peaks"][key] = max(row["peaks"].get(key, 0), val)
                last = now
                due = now + interval
            delay = max(0, due - time.monotonic_ns()) / 1e9
            if pidfd is None:
                time.sleep(min(delay, 0.005))
            else:
                select.select([pidfd], [], [], delay)
    finally:
        if pidfd is not None:
            os.close(pidfd)


def monitor(root, argv, env, args):
    stage = args.stage
    preflight = available(root)
    required = estimate(preflight)[f"{stage}_start_required_B"]
    row = dict(
        started=False,
        rc=None,
        reason=None,
        min_free_B=preflight,
        required_B=required,
        samples=0,
        peaks={},
        max_gap_ns=0,
        vanished=0,
        fd_unavailable=0,
    )
    with (
        (root / f"{stage}.stdout").open("xb") as stdout,
        (root / f"{stage}.stderr").open("xb") as stderr,
        (root / f"{stage}.samples.jsonl").open("x", encoding="ascii") as log,
    ):
        if STOP or preflight < required:
            row["reason"] = "interrupted" if STOP else "disk_guard_preflight"
            return row
        start = time.monotonic_ns()
        try:
            child = subprocess.Popen(
                argv,
                cwd=root / "work",
                env=env,
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=stdout,
                stderr=stderr,
            )
        except OSError as exc:
            row.update(reason="launch_error", error=repr(exc))
            return row
        row.update(started=True, pid=child.pid, start_ns=start)
        guard = Guard(root, child, start, args.timeout_s, preflight)
        record = None
        try:
            guard.thread.start()
            # Persist the process identity immediately, even if a service-level kill
            # prevents final receipt creation. Do not fsync the sample stream.
            save(
                root / "launch.json",
                dict(stage=stage, pid=child.pid, pgid=child.pid, start_ns=start),
            )
            record = observe(root, child, guard, start, args.sample_ms, log, row)
        except BaseException as exc:
            row["error"] = repr(exc)
            guard.abort("monitor_error")
        finally:
            guard.stop.set()
            if guard.thread.ident is not None:
                guard.thread.join()
            if child.returncode is None:
                guard.abort("monitor_error")
                record = guard.reap(0)
        row["guard"] = guard.row
        row["rc"] = child.returncode
        if record is None:
            row["reason"] = "monitor_error"
            return row
        status, usage, end = record
        guard.row["max_gap_ns"] = max(guard.row["max_gap_ns"], end - guard.prev)
        row.update(
            wait_status=status,
            end_ns=end,
            wall_ns=end - start,
            cpu_s=usage.ru_utime + usage.ru_stime,
            user_s=usage.ru_utime,
            system_s=usage.ru_stime,
            peak_rss_B=usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024),
            in_blocks=usage.ru_inblock,
            out_blocks=usage.ru_oublock,
            in_block_B=usage.ru_inblock * 512,
            out_block_B=usage.ru_oublock * 512,
        )
        row["min_free_B"] = min(row["min_free_B"], guard.row["min_free_B"])
        row["reason"] = guard.row["reason"]
        try:
            row["min_free_B"] = min(row["min_free_B"], available(root))
        except OSError as exc:
            row["reason"] = row["reason"] or "guard_error"
            row["postflight_error"] = repr(exc)
        if not row["reason"]:
            if row["min_free_B"] < RESERVE:
                row["reason"] = "disk_guard"
            elif STOP or end >= guard.deadline:
                row["reason"] = "interrupted" if STOP else "timeout"
            else:
                row["reason"] = "nonzero" if child.returncode else "ok"
        return row


def read_trial(trial):
    result = json.loads((trial / "result.json").read_bytes())
    check(
        result["version"] == FORMAT and result["stage"] == "build" and result["ok"],
        "not a successful build",
    )
    check(
        ref.digest(trial / "spec.json") == result["spec_sha256"], "modified build spec"
    )
    return result


def prepare(root, args):
    work = root / "work"
    work.mkdir()
    tmp = work / "tmp"
    tmp.mkdir()
    env = dict(
        PATH="/usr/bin:/bin",
        LC_ALL="C",
        TZ="UTC",
        HOME=str(work),
        TMPDIR=str(tmp),
        TMP=str(tmp),
        TEMP=str(tmp),
        TRIPLELIGHT_SCRATCH_DIR=str(tmp),
        RAYON_NUM_THREADS="4",
    )
    binary = args.binary.resolve(strict=True)
    check(binary.is_file() and os.access(binary, os.X_OK), "executable required")
    exe = metadata(binary)
    free = available(root)
    pre = dict(
        version=FORMAT,
        stage=args.stage,
        graph=GRAPH,
        graph_ledger_sha256=MAPPING_SHA,
        triples=ref.ROWS,
        host=host(),
        prepared_utc_ns=time.time_ns(),
        driver_sha256=ref.digest(HERE / "slimhdt.py"),
        reader_sha256=ref.digest(HERE / "recover.py"),
        binary=dict(**exe, sha256=ref.digest(binary)),
        expected_binary_sha256=args.binary_sha256,
        expected_boot_sha256=args.boot_sha256,
        timeout_s=args.timeout_s,
        sample_ms=args.sample_ms,
        guard_ms=round(WATCH_S * 1000),
        estimate=estimate(free),
        require_12g=args.require_12g,
        environment=env,
    )
    if args.stage == "build":
        source = args.hdt.resolve(strict=True)
        check(source.is_file(), "regular HDT source required")
        src = metadata(source)
        mode = args.mode
        if mode not in ("stock", "unset"):
            env["TL_SLIM_V5"] = mode
        dest = work / "snapshot"
        command = [
            str(binary),
            str(source),
            str(dest),
            "1",
            str(ref.ROWS),
            "--wdbench-13741626",
        ]
        pre.update(
            source=src,
            expected_hdt_sha256=HDT_SHA,
            source_policy="driver_prehash" if args.hash_input else "no_driver_prehash",
            expected_hdt_B=HDT_BYTES,
            workers=1,
        )
    else:
        trial = args.trial.resolve(strict=True)
        build = read_trial(trial)
        mode = build["mode"]
        dest = trial / "work" / "snapshot"
        command = [
            str(binary),
            "verify",
            str(dest),
            f"--scratch={tmp}",
            "--cache-mb=128",
        ]
        pre.update(
            trial=str(trial),
            trial_sha256=ref.digest(trial / "result.json"),
            cache_mib=128,
            trial_boot_sha256=build["boot_sha256"],
        )
    pre.update(argv=command, mode=mode, snapshot=str(dest))
    return pre


def controls(pre, args):
    check(
        not args.binary_sha256 or pre["binary"]["sha256"] == args.binary_sha256,
        "binary hash mismatch",
    )
    check(
        not args.boot_sha256 or pre["host"]["boot_sha256"] == args.boot_sha256,
        "boot mismatch",
    )
    if args.require_12g:
        cg = pre["host"]["cgroup"] or {}
        check(
            cg.get("memory.max") == str(12 * GIB) and cg.get("memory.swap.max") == "0",
            "12 GiB no-swap cgroup required",
        )
    if args.stage == "build":
        check(pre["source"]["bytes"] == HDT_BYTES, "wrong HDT size")
    else:
        check(
            pre["trial_boot_sha256"] == pre["host"]["boot_sha256"],
            "different build boot",
        )
        build = read_trial(Path(pre["trial"]))
        verify = ref.snapshot(Path(pre["snapshot"]), pre["mode"])
        check(
            ref.signature(verify) == ref.signature(build["snapshot"]),
            "snapshot changed after build",
        )


def unchanged(pre):
    paths = [pre["binary"]]
    if "source" in pre:
        paths.append(pre["source"])
    for entry in paths:
        check(
            all(entry[k] == v for k, v in metadata(Path(entry["path"])).items()),
            "input or binary changed",
        )


def transcript(root, stage, info):
    stdout = (root / f"{stage}.stdout").read_bytes().splitlines()
    stderr = (root / f"{stage}.stderr").read_bytes().splitlines()
    if stage == "build":
        check(
            all(stderr.count(notice) == 1 for notice in NOTICES),
            "missing or repeated HDT graph notice",
        )
    else:
        expected = [b"snapshot verified"] + [
            f"{name} {row['logical_B']} bytes".encode("ascii")
            for name, row in sorted(info["files"].items())
        ]
        check(stdout == expected, "unexpected verify transcript")


def run(args):
    root = args.output.absolute()
    if args.stage == "verify":
        trial = args.trial.resolve(strict=True)
        check(
            not root.resolve().is_relative_to(trial / "work"),
            "verification output inside build data",
        )
    root.mkdir(mode=0o700)
    root = root.resolve()
    stage = args.stage
    result = dict(version=FORMAT, stage=stage, ok=False, graph=GRAPH)
    try:
        pre = prepare(root, args)
        save(root / "spec.json", pre)
        result.update(
            mode=pre["mode"],
            boot_sha256=pre["host"]["boot_sha256"],
            spec_sha256=ref.digest(root / "spec.json"),
        )
        controls(pre, args)
        if stage == "build" and args.hash_input:
            result["prehash_sha256"] = ref.digest(args.hdt)
            check(result["prehash_sha256"] == HDT_SHA, "HDT digest mismatch")
        unchanged(pre)
        path = Path(pre["snapshot"])
        run = monitor(root, pre["argv"], pre["environment"], args)
        result[stage] = run
        save(root / f"{stage}.json", run)
        result["work_at_exit"] = inventory(root / "work")
        result["snapshot_files_at_exit"] = ref.members(path)
        if run["reason"] != "ok":
            result["reason"] = run["reason"]
            return 1
        unchanged(pre)
        check(
            result["work_at_exit"]["scratch_logical_B"] == 0,
            "visible scratch data left by successful worker",
        )
        info = ref.snapshot(path, pre["mode"])
        result["snapshot"] = info
        save(root / "snapshot.json", info)
        transcript(root, stage, info)
        check(not STOP, "interrupted")
        if stage == "build":
            if pre["mode"] in ("stock", "unset"):
                check(
                    info["manifest_sha256"] == ref.PINS["MANIFEST"],
                    "unexpected stock manifest",
                )
            result.update(
                reason="built_pending_verification",
                triples_per_s=ref.ROWS * 1e9 / run["wall_ns"],
            )
        else:
            check(
                ref.digest(Path(pre["trial"]) / "result.json") == pre["trial_sha256"],
                "build receipt changed",
            )
            original = read_trial(Path(pre["trial"]))
            check(
                ref.signature(info) == ref.signature(original["snapshot"]),
                "snapshot modified during verify",
            )
            result["reason"] = "native_verified"
        result["ok"] = True
        return 0
    except Exception as exc:
        result.update(reason="driver_error", error=repr(exc))
        return 1
    finally:
        result["signals"] = STOP.copy()
        result["finished_utc_ns"] = time.time_ns()
        result["cgroup_after"] = cgroup()
        result["artifacts"] = {
            p.name: dict(bytes=p.stat().st_size, sha256=ref.digest(p))
            for p in root.iterdir()
            if p.is_file()
        }
        save(root / "result.json", result)
        print(
            encode(
                {key: result[key] for key in ("stage", "ok", "reason")}
                | dict(output=str(root))
            ),
            end="",
        )


def positive(text):
    n = int(text)
    if n <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return n


def digest_arg(text):
    text = text.lower()
    if len(text) != 64 or set(text) - set("0123456789abcdef"):
        raise argparse.ArgumentTypeError("expected 64 SHA-256 hex digits")
    return text


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="stage", required=True)
    plan = commands.add_parser("estimate")
    plan.add_argument("--free-gib", type=positive, default=76)
    for stage in ("build", "verify"):
        cmd = commands.add_parser(stage)
        cmd.add_argument("--binary", type=Path, required=True)
        cmd.add_argument("--binary-sha256", type=digest_arg)
        cmd.add_argument("--boot-sha256", type=digest_arg)
        cmd.add_argument(
            "--require-12g",
            action="store_true",
            help="require 12 GiB memory.max and no swap",
        )
        cmd.add_argument("--output", "--out", type=Path, required=True)
        cmd.add_argument("--sample-ms", type=positive, default=100)
        cmd.add_argument(
            "--timeout-s", type=positive, default=10800 if stage == "build" else 7200
        )
        if stage == "build":
            cmd.add_argument("--mode", choices=ref.MODES, required=True)
            cmd.add_argument("--hdt", "--input", type=Path, required=True)
            cmd.add_argument(
                "--hash-input",
                action="store_true",
                help="extra complete SHA-256 pass before timing",
            )
        else:
            cmd.add_argument(
                "--trial",
                type=Path,
                required=True,
                help="successful build output directory",
            )
    return p


def main():
    args = parser().parse_args()
    if args.stage == "estimate":
        print(encode(estimate(args.free_gib * GIB)), end="")
        return 0
    os.umask(0o077)
    for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda signum, _frame: STOP.append(signum))
    try:
        return run(args)
    except (OSError, ValueError) as exc:
        print(f"trial output error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
