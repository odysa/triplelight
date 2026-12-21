"""Record the signed A69 interruption panel. The full input is needed only for recording."""
import argparse
import csv
import os
from pathlib import Path
import platform
import signal
import subprocess
import tempfile
from time import monotonic_ns

from evidence import require
from forest_panel import put
from moved_panel import build, known, policy
from signed_packet import N, check, oracle
from signed_scan import FIELDS, PIN, audit, prove, schedule
from transport_panel import DUMP, digest


def wait(process, timeout):
    """Keep the child's own CPU and RSS. Terminate a failed arm independently."""
    def expire(signum, frame):
        raise TimeoutError("query process exceeded the panel cap")

    previous = signal.signal(signal.SIGALRM, expire)
    signal.setitimer(signal.ITIMER_REAL, timeout)
    try:
        _, status, usage = os.wait4(process.pid, 0)
        expired = False
    except TimeoutError:
        process.kill()
        _, status, usage = os.wait4(process.pid, 0)
        expired = True
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
    process.returncode = os.waitstatus_to_exitcode(status)
    return expired, usage


def collect(job, binary, image, timeout):
    with tempfile.TemporaryFile("w+t") as stdout, tempfile.TemporaryFile("w+t") as stderr:
        args = [binary, image, job["mode"], *job["args"]]
        start = monotonic_ns()
        process = subprocess.Popen(args, env=dict(LC_ALL="C", **job["flags"]), stdout=stdout, stderr=stderr)
        expired, usage = wait(process, timeout)
        elapsed = monotonic_ns() - start
        stdout.seek(0)
        stderr.seek(0)
        raw = stdout.read()
        result = dict(exit=process.returncode, stderr=stderr.read(), timeout=expired, wall_ns=elapsed,
                      cpu_ns=round((usage.ru_utime+usage.ru_stime)*1e9),
                      rss=usage.ru_maxrss*(1 if platform.system() == "Darwin" else 1024))
    stream = csv.reader(raw.splitlines())
    columns = next(stream, None)
    if result["exit"] or result["stderr"] or expired or columns != FIELDS:
        return result | dict(raw=raw)
    try:
        rows = [[v if k == "sha256" else int(v) for k,v in zip(FIELDS, record, strict=True)]
                for record in stream]
    except ValueError as exc:
        return result | dict(raw=raw, failure=str(exc))
    return result | dict(rows=rows)


def record(data, out, builder, driver, timeout):
    path = data/"l4-10m-adaptive"/"rows.bin"
    proofs = {}
    failures = 0
    with out.open("x") as fp, tempfile.TemporaryDirectory() as tmp:
        try:
            packet = oracle(path)
            expected = check(packet)
        except Exception as exc:
            put(fp, dict(failure=repr(exc), phase="oracle"))
            raise
        put(fp, dict(pin=PIN, source=DUMP, edges=N, cases=packet, fields=FIELDS,
                     builder=digest(builder), driver=digest(driver), timeout_s=timeout,
                     system=platform.system(), arch=platform.machine(), cache="uncontrolled"))
        images = {}
        for layout, prior in known("split").items():
            env = policy("split", layout)
            image = Path(tmp)/layout
            try:
                meta = build(builder, f"@{path}", N, image, env)
                put(fp, dict(layout=layout, env=env, build=meta))
                require(meta["sha256"] == prior["sha256"], (layout, meta))
            except Exception as exc:
                put(fp, dict(layout=layout, phase="build", failure=repr(exc)))
                failures += 1
                continue
            print(layout, meta["image"], meta["sha256"], flush=True)
            images[layout] = image
        for job in schedule():
            arm = job["arm"]
            if job["layout"] not in images or (job["cycle"] and arm not in proofs):
                put(fp, dict(job=job, skipped="missing verified image or ordered proof"))
                failures += 1
                continue
            receipt = dict(job=job)
            try:
                result = collect(job, driver, images[job["layout"]], timeout)
                receipt["result"] = result
                seen = prove(job, result, expected, proofs)
                print(job["cycle"], arm, len(seen), round(result["wall_ns"]/1e9,3), flush=True)
            except Exception as exc:
                receipt["failure"] = repr(exc)
                print(job["cycle"], arm, "FAILED", str(exc)[:200], flush=True)
                failures += 1
            put(fp, receipt)
    require(not failures, (failures, "failed or skipped jobs retained in", out))
    audit(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("data","out","builder","driver"):
        parser.add_argument(f"--{arg}", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("timeout must be positive")
    record(args.data, args.out, args.builder, args.driver, args.timeout)
