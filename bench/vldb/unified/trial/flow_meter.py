"""Measure a native order pipeline including every reader, refusal and spill."""

from contextlib import ExitStack
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

from resources import space


def rss(pid):
    """Sample each live process. Shared pages may be charged more than once."""
    if sys.platform != "linux":
        return 0
    try:
        fields = Path(f"/proc/{pid}/statm").read_bytes().split()
    except (FileNotFoundError, ProcessLookupError):
        return 0
    return int(fields[1]) * os.sysconf("SC_PAGE_SIZE") if fields else 0


def reap(child, wait=False):
    """Return one wait4 receipt, including the process's own high-water mark."""
    pid, status, usage = os.wait4(child.pid, 0 if wait else os.WNOHANG)
    if not pid:
        return None
    child.returncode = os.waitstatus_to_exitcode(status)
    return dict(
        exit_code=child.returncode,
        user_s=usage.ru_utime,
        system_s=usage.ru_stime,
        max_rss_bytes=usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024),
        minor_faults=usage.ru_minflt,
        major_faults=usage.ru_majflt,
        in_blocks=usage.ru_inblock,
        out_blocks=usage.ru_oublock,
    )


def finish(children):
    for child in children.values():
        if child.returncode is None:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    return {key: reap(c, True) for key, c in children.items() if c.returncode is None}


def run(folder, producers, consumer, seconds, *, reserve, rss_limit, period=0.02):
    """Connect one or two native streams. Secondary input is inherited by FD."""
    if len(producers) not in (1, 2) or "worker" in producers:
        raise ValueError("one or two named readers required")
    if consumer.count("@second") != len(producers) - 1:
        raise ValueError("secondary pipe mismatch")
    scratch = folder / "scratch"
    scratch.mkdir()
    env = dict(
        PATH=os.environ["PATH"],
        LC_ALL="C",
        RAYON_NUM_THREADS="1",
        TMPDIR=str(scratch.resolve()),
    )
    with ExitStack() as stack:

        def stream(name):
            return stack.enter_context((folder / name).open("xb"))

        out = stream("stdout")
        err = stream("stderr")
        errors = {name: stream(name + ".log") for name in producers}
        reports = {}
        children = {}
        status = "ok"
        samples = peak_bytes = peak_rss = 0
        low = shutil.disk_usage(folder).free
        if low < reserve:
            raise ValueError("insufficient start reserve")
        start = time.perf_counter_ns()
        try:
            pipes = []
            for key, argv in producers.items():
                p = subprocess.Popen(
                    argv,
                    env=env,
                    start_new_session=True,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=errors[key],
                )
                children[key] = p
                pipes.append(stack.enter_context(p.stdout))
            extra = tuple(item.fileno() for item in pipes[1:])
            argv = [
                f"/dev/fd/{extra[0]}" if item == "@second" else item
                for item in consumer
            ]
            children["worker"] = subprocess.Popen(
                argv,
                env=env,
                start_new_session=True,
                stdin=pipes[0],
                stdout=out,
                stderr=err,
                pass_fds=extra,
            )
            # No reader survives in the parent if the worker stops early.
            for pipe in pipes:
                pipe.close()
            while len(reports) < len(children):
                current = 0
                for key, child in children.items():
                    if key in reports:
                        continue
                    data = reap(child)
                    if data is None:
                        current += rss(child.pid)
                    else:
                        reports[key] = data
                        if data["exit_code"] != 0:
                            status = "failed"
                peak_rss = max(peak_rss, current)
                peak_bytes = max(peak_bytes, space(scratch))
                samples += 1
                low = min(low, shutil.disk_usage(folder).free)
                if len(reports) == len(children):
                    break
                if time.perf_counter_ns() - start >= seconds * 10**9:
                    status = "timeout"
                elif low < reserve:
                    status = "disk"
                elif current > rss_limit:
                    status = "rss"
                if status in {"disk", "timeout", "rss"}:
                    break
                time.sleep(period)
        finally:
            reports.update(finish(children))
        elapsed = time.perf_counter_ns() - start
        peaks = [r["max_rss_bytes"] for r in reports.values()]
        return dict(
            status=status,
            processes=reports,
            wall_ns=elapsed,
            rss_sampled_bytes=peak_rss if sys.platform == "linux" else None,
            rss_largest_process=max(peaks),
            rss_sum_of_maxima=sum(peaks),
            temporary_peak_sampled_bytes=max(peak_bytes, space(scratch)),
            temporary_end_bytes=space(scratch),
            samples=samples,
            sample_interval_s=period,
            free_low_bytes=low,
        )
