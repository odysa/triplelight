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
import re
import shutil
import signal
import stat
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from hashlib import sha256 as digest_bytes

from layout_trials import FILES, NAMES, evict, formats as layout_formats, resident_pages
from storage import boot_id, sha256, store_files

HERE = Path(__file__).resolve().parent
TRIPLES = 1_253_567_798
REFERENCE = "6dba55f253a8fb23b1c81c0dde2050990ecae31d50756dab6e30b28be495d202"
DICTIONARY = "6730756e37e9a648661c884413ff0d24a26ef4805c12797bf3922105c1ab9d5b"
CODES = 364_803_889
CONSTRUCTION = dict(TL_BUILD_CODES="compact", TL_BUILD_TERMS="stitch", TL_BUILD_RUNS="packed")
DEBIT = 64
LAYOUT = dict(TL_TERM_PACK="iri", TL_POS_CALL_BYTES=str(DEBIT))
# The candidate's control uses the same executable as all other candidate
# arms. Only main uses the independent pinned baseline binary.
ARMS = {
    "main": ("control", {}),
    "control": ("control", {}),
    "adaptive": ("adaptive", {}),
    "shared": ("shared", {}),
    "combined": ("combined", {}),
    "codes": ("control", {"TL_BUILD_CODES": "compact"}),
    "terms": ("control", {"TL_BUILD_TERMS": "stitch"}),
    "plain": ("control", {"TL_BUILD_RUNS": "plain"}),
    "packed": ("control", {"TL_BUILD_RUNS": "packed"}),
    "build": ("control", CONSTRUCTION),
    "iri": ("combined", {"TL_TERM_PACK": "iri"}),
    "priced": ("combined", {"TL_POS_CALL_BYTES": str(DEBIT)}),
    "layout": ("combined", LAYOUT),
    "integrated": ("combined", CONSTRUCTION | LAYOUT),
}
COLUMNS = ("elapsed_ns", "published", "scratch", "unlinked", "all", "free", "rss", "io_read", "io_write")
LOW_SPACE = 4_000_000_000
SOFT_CAP = 56_400_000_000
TIMEOUT = {"build": 5_400, "verify": 3_600}
SOURCE = {
    "dictionary.unified": DICTIONARY,
    "MANIFEST": REFERENCE,
    "spo": "1036247d079fa818b128cc45df0f753b096a3927790d35acd4428f385b41ffe1",
    "pos": "9273b825aad517ac5a0a81d9a6d2d7c41f305d1ec2f0d27ad802a14117fce476",
    "pso": "b6c0e858f4df29fcf4a2f0e84b11cc853936e1ad10a2f449a261de5fcbd4de95",
    "osp": "fce6e216f16ec708d72de68d4411ee4aef69851e62a4b54a51d245cd0a9fd721",
}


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
    base, extra = ARMS[arm]
    _, projection, coding = NAMES[base]
    flags = dict(RAYON_NUM_THREADS="4", TL_FAST_V5="0", TL_BUILD_TRACE="1")
    if projection != "off":
        flags["TL_SHARED_POS"] = projection
    if coding != "off":
        flags["TL_ADAPTIVE"] = coding
    return flags | extra


def formats(arm):
    return layout_formats(ARMS[arm][0])


def expected_formats(arm, actual_pos):
    expected = formats(arm)
    if expected["pos"].startswith("RDFPOS") and actual_pos == expected["osp"]:
        # Memory admission may decline POS scatter. Distinguish the
        # resulting ordinary POS from a successful sharing experiment.
        expected["pos"] = expected["osp"]
    return expected


def check_files(arm, files):
    require(set(files) == set(SOURCE), "order set")
    expected = expected_formats(arm, files["pos"]["magic"])
    iri = "TL_TERM_PACK" in env_for(arm)
    for name, entry in files.items():
        if name in expected:
            require(entry["magic"] == expected[name], "unexpected " + name + " format")
        if (expected.get(name) == "RDFIDX05" or (name == "dictionary.unified" and not iri)
                or (name == "MANIFEST" and not iri and set(expected.values()) == {"RDFIDX05"})):
            require(entry["sha256"] == SOURCE[name], "source mismatch " + name)
    return expected


def build_trace(path):
    """Keep the actual admitted strategy, including every fallback."""
    lines = path.read_text().splitlines()
    for expected in (
        "derived WDBench 13741626: 1 language tag and 54 IRI substitutions",
        "Domains { shared: 33580954, subjects: 92498623, predicates: 8604, objects: 305877616 }",
        f"825288511 predicate groups, {TRIPLES} triples",
    ):
        require(lines.count(expected) == 1, "HDT input mismatch")
    trace = {}
    for line in lines:
        if not line.startswith("[build "):
            continue
        match = re.fullmatch(r"\[build (codes|terms|runs)\] (.+)", line)
        require(match, "unknown build trace")
        fields = {}
        for item in match[2].split():
            key, value = item.split("=")
            require(key not in fields, "duplicate build trace field")
            fields[key] = int(value) if value.isdecimal() else {"true": True, "false": False}.get(value, value)
        stage = fields.pop("perm").lower() if match[1] == "runs" else match[1]
        require(stage not in trace, "duplicate build stage")
        trace[stage] = fields
    return trace


class DescriptorAccessError(PermissionError):
    """The kernel denied a live-process file descriptor observation."""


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
        except PermissionError as exc:
            raise DescriptorAccessError(*exc.args) from exc
    return sizes


def sample_disk(folder, store, pid, exited):
    """Drop a torn live sample only after the parent confirms child exit."""
    try:
        return disk_usage(folder, store, pid)
    except DescriptorAccessError:
        # During exit procfs may revoke fd access before waitid wakes the
        # parent. Never turn this into a live sample with zero unlinked bytes.
        # A persistent denial for a running builder is a measurement failure.
        if pid is None or not exited.wait(0.1):
            raise
        return None


def io_counters(pid):
    # Some Linux workers deny ptrace-class access even to a direct child.
    # The lifecycle and disk ledger still have to survive the denial.
    try:
        lines = Path(f"/proc/{pid}/io").read_text().splitlines()
    except (PermissionError, FileNotFoundError, ProcessLookupError):
        return None
    return {name: int(value) for name, value in (line.split(": ") for line in lines)}


def measured_io(io):
    required = ("read_bytes", "write_bytes", "rchar", "wchar", "syscr", "syscw")
    return isinstance(io, dict) and all(type(io.get(k)) is int and io[k] >= 0 for k in required)


# Standalone runs keep the strict procfs contract. The new mirror chooses
# the same exit meter before every launch, including children where both
# observations succeed. Never manufacture missing character or call counts.
PROCFS = "wdbench-hdt-layout-v2"
BLOCKS = "wdbench-hdt-layout-v3"
METER = "linux-wait4-blocks-v1"


def io_totals(receipt, phase, *, complete=True):
    """Check final accounting against the observed sample maxima.

    Linux task_io_get_{in,ou}block divides per-task byte counters by 512.
    Reject even sub-block disagreement for this page-aligned workload.
    A measurement with a missing cold read is not an accepted zero.
    """
    p = receipt[phase]
    io = p["process_io"]
    blocks = p["input_blocks"], p["output_blocks"]
    require(all(type(v) is int and v >= 0 for v in blocks), "invalid wait4 units")
    require(io is None or measured_io(io), "invalid process IO")
    proc = (None, None) if io is None else (io["read_bytes"], io["write_bytes"])
    if receipt["format"] == PROCFS:
        require("io_meter" not in receipt, "mixed IO contract")
        require(not complete or io is not None, "missing process IO")
        return proc
    require(receipt["format"] == BLOCKS and receipt.get("io_meter") == METER, "unknown IO contract")
    totals = tuple(512 * n for n in blocks)
    if complete:
        require(totals[0] > 0 and (phase != "build" or totals[1] > 0), "missing wait4 traffic")
        observed = p["observed_read"], p["observed_write"]
        require(all(type(x) is int and 0 <= x <= y for x, y in zip(observed, totals)),
                "unconfirmed sample IO")
        require(io is None or proc == totals, "proc and wait4 disagree")
    return totals


def counters(pid):
    try:
        resident = int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * mmap.PAGESIZE
        io = io_counters(pid)
        if io is None:
            return resident, None, None
        return resident, io["read_bytes"], io["write_bytes"]
    except (FileNotFoundError, ProcessLookupError):
        return 0, None, None


class Peaks:
    def __init__(self):
        self.maxima = dict.fromkeys(COLUMNS[1:], 0)
        self.maxima.update(io_read=None, io_write=None)
        self.scratch = self.count = self.last = self.gap = 0
        self.minimum_free = None
        self.final = None

    def observe(self, row):
        require(len(row) == len(COLUMNS), "sample width")
        absent = row[-2] is None and row[-1] is None
        values = row[:-2] if absent else row
        require(all(type(x) is int and x >= 0 for x in values), "sample")
        now, output, temp, gone, total, free = row[:6]
        require(now >= self.last and total == output + temp + gone, "sample accounting")
        self.count += 1
        self.scratch = max(self.scratch, temp + gone)
        self.minimum_free = free if self.minimum_free is None else min(self.minimum_free, free)
        self.gap = max(self.gap, now - self.last)
        self.last = now
        self.final = output, temp + gone
        for label, value in zip(COLUMNS[1:], values[1:]):
            previous = self.maxima[label]
            self.maxima[label] = value if previous is None else max(previous, value)

    def report(self):
        require(self.count, "empty ledger")
        return dict(samples=self.count, max_gap_ns=self.gap, max_allocated=self.maxima["all"],
                    max_output=self.maxima["published"], max_temporary=self.scratch,
                    max_unlinked=self.maxima["unlinked"], min_free=self.minimum_free,
                    max_sampled_rss=self.maxima["rss"], last_sample_ns=self.last,
                    final_output=self.final[0], final_temporary=self.final[1],
                    observed_read=self.maxima["io_read"], observed_write=self.maxima["io_write"])


def measure(command, env, folder, store, output, phase, interval=0.1, low=LOW_SPACE, timeout=None):
    """wait4 measures this process including its threads. Stop the child if disk headroom vanishes."""
    finished = threading.Event()
    aborted = threading.Event()
    expired = threading.Event()
    series = output / f"{phase}.jsonl.gz"
    log = output / f"{phase}.log"

    def stop(pid, hard=False):
        # The parent uses WNOWAIT until we have joined this thread. A
        # numeric PID cannot be recycled between observation and signal.
        try:
            os.kill(pid, signal.SIGKILL if hard else signal.SIGTERM)
        except ProcessLookupError:
            pass

    def monitor(child, start):
        peaks = Peaks()
        stopping = None
        try:
            with gzip.open(series, "xt", compresslevel=1) as stream:
                while True:
                    last = finished.is_set()
                    pid = None if last else child.pid
                    sizes = sample_disk(folder, store, pid, finished)
                    if sizes is None:
                        # Rescan the complete tree in the final, post-exit round.
                        continue
                    free = shutil.disk_usage(folder).free
                    usage = (0, None, None) if last else counters(pid)
                    row = [time.monotonic_ns() - start, *sizes, sum(sizes), free, *usage]
                    peaks.observe(row)
                    stream.write(json.dumps(row, separators=(",", ":")) + "\n")
                    if last:
                        break
                    if not finished.is_set():
                        if free < low:
                            aborted.set()
                        if timeout is not None and row[0] >= timeout * 1e9:
                            expired.set()
                        if aborted.is_set() or expired.is_set():
                            if stopping is None:
                                stopping = row[0]
                            stop(child.pid, row[0] - stopping > 2_000_000_000)
                    finished.wait(interval)
            return peaks.report()
        except BaseException:
            if not finished.is_set():
                stop(child.pid, hard=True)
            raise

    with log.open("xb") as f, ThreadPoolExecutor(max_workers=1) as pool:
        start = time.monotonic_ns()
        with subprocess.Popen(command, env=env, stdout=f, stderr=subprocess.STDOUT) as child:
            capture = pool.submit(monitor, child, start)
            try:
                os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT)
                wall = time.monotonic_ns() - start
                # Read final Linux accounting before reaping. Sample maxima
                # can miss writes immediately preceding process exit.
                final_io = io_counters(child.pid)
            except BaseException:
                stop(child.pid, hard=True)
                raise
            finally:
                finished.set()
                try:
                    summary = capture.result()
                finally:
                    _, status, usage = os.wait4(child.pid, 0)
                    child.returncode = os.waitstatus_to_exitcode(status)
    return dict(status=child.returncode, pid=child.pid, start_ns=start, wall_ns=wall,
                user_s=usage.ru_utime, sys_s=usage.ru_stime,
                peak_rss=usage.ru_maxrss * (1 if platform.system() == "Darwin" else 1024),
                low_space=aborted.is_set(), timed_out=expired.is_set(), timeout_s=timeout,
                process_io=final_io, input_blocks=usage.ru_inblock, output_blocks=usage.ru_oublock,
                over_soft_cap=summary["max_allocated"] > SOFT_CAP,
                sample_interval_ms=round(1000 * interval),
                log_sha256=sha256(log), samples_sha256=sha256(series), **summary)


def pos_traffic(path, reference=None):
    """One miss per POS frame. Read requests exclude directories and caches."""
    import struct
    from verify_frames import BLOCK, DIRECTORY, HEADER, REFERENCE as donor
    with ExitStack() as stack:
        def mapped(p):
            fd = stack.enter_context(p.open("rb"))
            return stack.enter_context(mmap.mmap(fd.fileno(), 0, access=mmap.ACCESS_READ))

        data = mapped(path)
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
        violations = excess = largest = 0
        if reference:
            base = mapped(reference)
            require(HEADER.unpack_from(base) == (b"RDFIDX05", rows, BLOCK), "wrong V5 order")
            directory = len(base) - frames * DIRECTORY.size - 32
            require(directory >= HEADER.size, "short V5 POS")
        for i in range(frames):
            packed, = length.unpack_from(data, start + (i + 1) * DIRECTORY.size - length.size)
            rank, n = divmod(packed, 1 << 32) if projected else (i, packed)
            require(rank < frames and cursor + n <= start, "invalid POS extent")
            charge = n
            if projected and n == donor.size:
                count = min(BLOCK, rows - rank * BLOCK)
                offset, skip, last, left, _, right, crc = donor.unpack_from(data, cursor)
                split = skip + count > BLOCK
                require(offset >= HEADER.size and skip + count <= split * BLOCK + last + 1
                        and 27 <= left <= maximum
                        and (27 <= right <= maximum if split else right == crc == 0), "invalid OSP extent")
                calls += 1
                size += left + right
                charge += left + right + DEBIT
                decoded += 1 + split
                borrowed += count
            else:
                require(27 <= n <= maximum, "invalid inline POS length")
            if reference:
                # POS is physically reordered. Its comparison frame in V5
                # has the same logical rank, usually a different byte offset.
                limit, = length.unpack_from(base, directory + (rank + 1) * DIRECTORY.size - length.size)
                require(27 <= limit <= maximum, "invalid V5 POS length")
                if charge > limit:
                    violations += 1
                    excess += charge - limit
                    largest = max(largest, charge - limit)
            cursor += n
        require(cursor == start, "incomplete POS payload")
        traffic = dict(frames=frames, pos_bytes=start - HEADER.size, osp_calls=calls, osp_bytes=size,
                       osp_frame_decodes=decoded, borrowed_rows=borrowed)
        if reference:
            traffic.update(v5_bytes=directory-HEADER.size, debit_per_read=DEBIT, over_budget=violations,
                           total_excess=excess, largest_excess=largest)
        return traffic


def dictionary_id(store):
    with (store / "dictionary.unified").open("rb") as source:
        source.seek(-32, os.SEEK_END)
        return source.read().hex()


def check_manifests(report):
    ids = {entry["order"]: entry["identities"] for entry in report["orders"]}
    # The manifest follows Perm::ALL, whose POS precedes OSP.
    for side, expected in enumerate((REFERENCE, report["files"]["MANIFEST"]["sha256"])):
        encoded = bytearray(b"RDFSNAP6\x1d\x00")
        encoded.extend(bytes.fromhex(report["dictionary_ids"][side]))
        for key in ("spo", "pso", "pos", "osp"):
            encoded.extend(bytes.fromhex(ids[key][side]))
        require(len(encoded) == 170 and digest_bytes(encoded).hexdigest() == expected, "manifest identity drift")


def cool(probe):
    observations = []
    for _ in range(3):
        observations.append(probe())
        if observations[-1] == 0:
            break
    return observations


def inventory(store):
    files = store_files(store, 4)
    for name in FILES[2:]:
        with (store / name).open("rb") as src:
            files[name]["magic"] = src.read(8).decode("ascii")
            require(int.from_bytes(src.read(8), "little") == TRIPLES, "unexpected " + name + " count")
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
    report.update(free_before=shutil.disk_usage(folder).free, soft_cap=SOFT_CAP, low_space=LOW_SPACE)
    require(report["free_before"] > SOFT_CAP + LOW_SPACE, "insufficient space before build")
    require(args.source.is_file() and sha256(args.source) == dataset["hdt_sha256"], "source")
    require(sha256(args.reference / "MANIFEST") == REFERENCE
            and sha256(args.reference / "dictionary.unified") == DICTIONARY, "reference")
    build = args.bin / "triplelight-import-hdt"
    verify = args.bin / "triplelight"
    settings = env_for(args.arm)
    if "TL_TERM_PACK" in settings:
        from check_packed import zstd
        zstd()
    report.update(variant=dataset["variant"], variant_sha256=sha256(variant), triples=TRIPLES,
                  source_sha256=dataset["hdt_sha256"], original=REFERENCE,
                  binaries={x.name: sha256(x) for x in [build, verify]}, build_env=settings,
                  workers=1, verify_cache_mib=128, sampling_columns=COLUMNS,
                  scripts={n: sha256(HERE / n) for n in ("hdt_layout.py", "layout_trials.py",
                           "verify_frames.py", "check_packed.py", "storage.py")})
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_"))}
    env.update(TMPDIR=str(scratch.resolve()), TRIPLELIGHT_SCRATCH_DIR=str(scratch.resolve()),
               RAYON_NUM_THREADS="4")
    with args.source.open("rb") as source:
        def evict_source():
            os.posix_fadvise(source.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            return resident_pages(source.fileno()) * mmap.PAGESIZE

        report["source_resident"] = cool(evict_source)
    receipt = output / "receipt.json"
    save(receipt, report)
    report["build"] = measure(
        [build, args.source, store, "1", str(TRIPLES), "--wdbench-13741626"],
        env | settings, folder, store, output, "build", timeout=TIMEOUT["build"])
    save(receipt, report)
    io_totals(report, "build")
    require(report["build"]["status"] == 0 and not report["build"]["timed_out"]
            and not report["build"]["low_space"], "import failed")
    report["trace"] = build_trace(output / "build.log")
    report["files"] = inventory(store)
    report["bytes"] = sum(entry["bytes"] for entry in report["files"].values())
    check_files(args.arm, report["files"])
    report["pos_fallback"] = report["files"]["pos"]["magic"] != formats(args.arm)["pos"]
    report["pos_traffic"] = pos_traffic(store / "pos", args.reference / "pos")
    report["dictionary_ids"] = [dictionary_id(p) for p in (args.reference, store)]
    if "TL_TERM_PACK" in settings:
        from check_packed import compare_iri
        report["term_audit"] = compare_iri(args.reference, store)
    report["verify_resident"] = cool(lambda: evict(store))
    save(receipt, report)
    report["verify"] = measure([verify, "verify", store, f"--scratch={scratch}", "--cache-mb=128"],
                               env, folder, store, output, "verify", timeout=TIMEOUT["verify"])
    save(receipt, report)
    io_totals(report, "verify")
    require(report["verify"]["status"] == 0 and not report["verify"]["timed_out"]
            and not report["verify"]["low_space"] and
            b"snapshot verified" in (output / "verify.log").read_bytes().splitlines(), "deep check failed")
    from verify_frames import compare
    selection = dict(prefix=None, samples=512, width=2, seed=44)
    report["ordinal_selection"] = selection
    report["orders"] = [compare(args.reference, store, order, selection) for order in FILES[2:]]
    check_manifests(report)
    require(all(x["rows"] == TRIPLES for x in report["orders"]), "unexpected row count")
    require(sha256(store / "MANIFEST") == report["files"]["MANIFEST"]["sha256"], "output drift")
    require({p.name: sha256(p) for p in [build, verify]} == report["binaries"], "binary drift")
    require(sha256(args.reference / "MANIFEST") == REFERENCE and boot_id() == report["boot"], "context changed")
    if "TL_POS_CALL_BYTES" in settings:
        require(report["pos_traffic"]["over_budget"] == 0, "POS admissibility failure")
    report["complete"] = True


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("arm", choices=ARMS)
    for field in ("bin", "source", "reference", "output"):
        p.add_argument(field, type=Path)
    p.add_argument("--revision", help="full source revision of the measured binary pair")
    p.add_argument("--io-meter", choices=[METER], help="use Linux wait4 units for both phases")
    args = p.parse_args()
    args.output.mkdir()
    report = dict(format=PROCFS, arm=args.arm, boot=boot_id(), kernel=platform.release(),
                  revision=args.revision, architecture=platform.machine(),
                  start_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), complete=False)
    if args.io_meter:
        report.update(format=BLOCKS, io_meter=args.io_meter)
    try:
        if args.revision:
            require(re.fullmatch("[0-9a-f]{40}", args.revision), "invalid revision")
        run(args, report)
    except BaseException as error:
        report["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        report["end_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        save(args.output / "receipt.json", report)


if __name__ == "__main__":
    main()
