"""Optional single-worker remeasurement. Process records and single-call clocks stay separate."""

import csv
import ctypes
import json
import os
from pathlib import Path
import signal
from contextlib import ExitStack
import sys
import time

STAGES = ("BASE", "RAW", "BOTH", "LIVE")


def require(value, message):
    if not value:
        raise ValueError(message)


def resident(pid):
    if sys.platform == "linux":
        lines = Path(f"/proc/{pid}/status").read_text().splitlines()
        matches = [line.split() for line in lines if line.startswith("VmRSS:")]
        require(len(matches) == 1 and matches[0][2:] == ["kB"], "resident bytes unavailable")
        value = int(matches[0][1]) * 1024
    else:
        # Darwin PROC_PIDTASKINFO, proc_taskinfo.pti_resident_size.
        fn = ctypes.CDLL("/usr/lib/libproc.dylib").proc_pidinfo
        fn.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int]
        fn.restype = ctypes.c_int
        data = (ctypes.c_uint64 * 12)()
        require(fn(pid, 4, 0, data, 96) == 96, "resident bytes unavailable")
        value = data[1]
    require(value > 0, "invalid RSS sample")
    return value


def slot(cmd, stem, memory, deadline):
    path = stem.with_suffix(".out")
    errors = stem.with_suffix(".err")
    metrics = {}
    # Direct spawn keeps Python's runtime out of the child high-water mark.
    argv = list(map(os.fspath, cmd))
    env = dict(LC_ALL="C", PATH="/usr/bin:/bin", TMPDIR=str(stem.parent))
    with path.open("xb") as sink, errors.open("xb") as err, ExitStack() as stack:
        dup = os.POSIX_SPAWN_DUP2
        actions = [(dup, err.fileno(), 2)]
        if memory:
            rx, tx = os.pipe()
            source = stack.enter_context(os.fdopen(rx, "rb"))
            child_output = stack.enter_context(os.fdopen(tx, "wb"))
            rx, tx = os.pipe()
            child_input = stack.enter_context(os.fdopen(rx, "rb"))
            ack = stack.enter_context(os.fdopen(tx, "wb", buffering=0))
            actions.extend([(dup, child_output.fileno(), 1), (dup, child_input.fileno(), 0)])
        else:
            actions.append((dup, sink.fileno(), 1))
        start = time.perf_counter_ns()
        remaining = min(90, (deadline - start) / 1e9)
        require(remaining > 0, "schedule deadline")
        pid = os.posix_spawn(argv[0], argv, env, file_actions=actions)
        try:
            signal.setitimer(signal.ITIMER_REAL, remaining)
            if memory:
                child_output.close()
                child_input.close()
                for stage in STAGES:
                    line = source.readline(256)
                    sink.write(line)
                    require(line == (stage + "\n").encode(), "unexpected memory stage")
                    metrics["rss_" + stage.lower()] = resident(pid)
                    ack.write(b"+")
                sink.write(source.read(1024))
            _, status, usage = os.wait4(pid, 0)
        except BaseException:
            signal.setitimer(signal.ITIMER_REAL, 0)
            try:
                if os.waitpid(pid, os.WNOHANG)[0] == 0:
                    os.kill(pid, signal.SIGKILL)
                    os.waitpid(pid, 0)
            except ChildProcessError:
                pass
            raise
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
        elapsed = time.perf_counter_ns() - start
        code = os.waitstatus_to_exitcode(status)
    stats = dict(
        wall_ns=elapsed,
        user_ns=round(usage.ru_utime * 1e9),
        system_ns=round(usage.ru_stime * 1e9),
        peak_rss=usage.ru_maxrss * (1024 if sys.platform == "linux" else 1),
        major=usage.ru_majflt,
        minor=usage.ru_minflt,
    )
    prefix = "memory_" if memory else "query_"
    metrics.update({prefix + k: v for k, v in stats.items()})
    with stem.with_suffix(".json").open("x") as log:
        json.dump(dict(status=code, metrics=metrics), log, sort_keys=True)
    require(code == 0 and not errors.stat().st_size, "failed child " + stem.name)
    return metrics, path.read_text().splitlines()


def schedule(r):
    for b, row in enumerate(r["SCHEDULE"]):
        for memory in (bool(b % 2), not bool(b % 2)):
            for position, letter in enumerate(row):
                yield b, position, r["LAYOUTS"]["ABCD".index(letter)], memory


def parse(lines, header, n, memory):
    if memory:
        require(lines == [*STAGES, header], "incomplete memory child")
        return {}, []
    require(
        len(lines) == n + 7 and lines[0] == header and lines[-1] == f"OK {n}", "incomplete sweep"
    )

    def values(line, prefix, count):
        parts = line.split()
        require(parts[: len(prefix)] == prefix and len(parts) == len(prefix) + count, "wrong event")
        data = parts[len(prefix) :]
        require(all(v.isascii() and v.isdecimal() for v in data), "invalid duration")
        return list(map(int, data))

    metrics = dict(
        zip(("read_ns", "validate_ns", "drop_ns"), values(lines[1], ["OPEN"], 3), strict=True)
    )
    ticks = [values(line, ["Q", str(i)], 4) for i, line in enumerate(lines[2:-5])]
    for j, line in enumerate(lines[-5:-1]):
        (value,) = values(line, ["SWEEP", str(j)], 1)
        require(value > 0, "zero batch time")
        metrics[f"sweep{j}_ns"] = value
    metrics.update(first_calls=n, warm_calls=3 * n, sweep_calls=4 * n, checked_answers=8 * n)
    return metrics, ticks


def timeout(signum, frame):
    raise TimeoutError("child deadline")


def measure(out, analysis, images):
    r = analysis["R"]
    folder = out / "clock"
    folder.mkdir()
    data = out / "data"
    n = r["N"]
    records = {}
    clocks = {a: [[] for i in range(n)] for a in r["LAYOUTS"]}
    previous = signal.signal(signal.SIGALRM, timeout)
    deadline = time.perf_counter_ns() + 1800 * 10**9
    try:
        for b, p, a, memory in schedule(r):
            image, wire, live = images[a]
            record = records.setdefault(
                (a, b), dict(layout=a, block=b, position=p, index_bytes=wire, retained_bytes=live)
            )
            mode = "memory" if memory else "query"
            cmd = [out / "reader", mode, image]
            if not memory:
                cmd.extend([out / "cases.txt", str(b)])
            metrics, lines = slot(cmd, folder / f"{b}-{mode}-{p}-{a}", memory, deadline)
            record.update(metrics)
            other, ticks = parse(lines, f"IMAGE {wire} {live} {r['ROWS']}", n, memory)
            record.update(other)
            if not memory:
                for dest, values in zip(clocks[a], ticks, strict=True):
                    require(len(dest) == 4 * b, "block order")
                    dest.extend(values)
        require(time.perf_counter_ns() <= deadline, "schedule deadline")
    finally:
        signal.signal(signal.SIGALRM, previous)
    with (data / "processes.csv").open("x", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=r["PROCESS"].split(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records.values())
    fields = [f"b{b}_{p}" for b in r["BLOCKS"] for p in ("first", "warm1", "warm2", "warm3")]
    for a, rows in clocks.items():
        with (data / f"{a}.csv").open("x", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(["id", *fields])
            writer.writerows([i, *v] for i, v in enumerate(rows))
