#!/usr/bin/env python3
"""Collect a bounded, anonymous POS frame journal and verify against an independent replay."""
import argparse
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import time

import pos_stream
from stream_certificate import BUDGET, SCENARIOS, parse, require

REVISION = "31edb45000f95c1c8ef8ec58da11dd2f639205c8"
VERSION = "pos-buffer-audit-v1"
DEADLINE = 5400
MAX_FILE = 41 << 20
LOG_LIMIT = 65536
CHUNK = 256 << 10


def geometry(snapshot):
    count = (snapshot["rows"] + 255) // 256
    require(0 <= count <= 1 << 23 and count * 8 <= 40 << 20, "trace exceeds disk reservation")
    return count * 8


def fingerprint(path):
    size = path.stat().st_size
    require(size <= MAX_FILE, "oversized journal file")
    with path.open("rb") as inp:
        digest = sha256()
        while part := inp.read(CHUNK):
            digest.update(part)
    return dict(bytes=size, sha256=digest.hexdigest())


def unpack(path, expected):
    """Never expand even a malformed input beyond its agreed length."""
    require(path.stat().st_size <= MAX_FILE, "oversized gzip file")
    with gzip.open(path, "rb") as src:
        while expected:
            part = src.read(min(expected, CHUNK))
            require(part, "truncated journal")
            expected -= len(part)
            yield part
        require(not src.read(1), "oversized journal")


def compress(directory):
    raw, packed = (directory / name for name in ("frames.raw", "frames.gz"))
    before = fingerprint(raw)
    start = time.monotonic_ns()
    with raw.open("rb") as src, packed.open("xb") as output:
        with gzip.GzipFile(fileobj=output, filename="", mode="wb", mtime=0, compresslevel=6) as gz:
            while data := src.read(CHUNK):
                gz.write(data)
    elapsed = time.monotonic_ns() - start
    after = fingerprint(packed)
    check = sha256()
    for data in unpack(packed, before["bytes"]):
        check.update(data)
    require(check.hexdigest() == before["sha256"], "compression round trip failed")
    raw.unlink()
    return dict(raw=before, gzip=after, compression_ns=elapsed)


def measure(binary, snapshot, directory, record):
    env = dict(PATH=os.defpath, LC_ALL="C", TL_POS_AUDIT_FRAMES="1", TL_POS_BUFFERS="auto")
    if record["graph"].endswith("-v6"):
        env["TL_ADAPTIVE"] = "all"
    expected = geometry(record["snapshot"])

    def limit():
        resource.setrlimit(resource.RLIMIT_FSIZE, (expected, expected))
        signal.alarm(DEADLINE)

    with (directory / "frames.raw").open("xb") as raw:
        start = time.monotonic_ns()
        with subprocess.Popen([binary, snapshot, str(BUDGET >> 20)], env=env, stdin=subprocess.DEVNULL,
                              stdout=raw, stderr=subprocess.PIPE, preexec_fn=limit) as job:
            log = job.stderr.read(LOG_LIMIT + 1)
            if len(log) > LOG_LIMIT:
                job.kill()
            _, status, usage = os.wait4(job.pid, 0)
            job.returncode = os.waitstatus_to_exitcode(status)
        elapsed = time.monotonic_ns() - start
    scale = 1024 if record["host"]["system"] == "Linux" else 1
    record["run"] = dict(raw=log.decode("utf-8", "replace"), exit_code=job.returncode,
                         wall_ns=elapsed, user_s=usage.ru_utime, sys_s=usage.ru_stime,
                         peak_rss_bytes=scale * usage.ru_maxrss, block_in=usage.ru_inblock,
                         block_out=usage.ru_oublock, major_faults=usage.ru_majflt,
                         swaps=usage.ru_nswap, adaptive=env.get("TL_ADAPTIVE"))
    record["journal"] = compress(directory)


def check(record):
    require(record["version"] == VERSION and record["revision"] == REVISION,
            "unknown campaign")
    require("failure" not in record and record["stable"] is True, "failed capture")
    graph = record["graph"]
    pos_stream.require_snapshot(record["snapshot"], graph)
    job = record["run"]
    require(job["adaptive"] == ("all" if graph.endswith("-v6") else None)
            and job["wall_ns"] > 0 and job["peak_rss_bytes"] > 0
            and job["exit_code"] == 0 and len(job["raw"].encode()) <= LOG_LIMIT, "invalid run")
    require(record["journal"]["raw"]["bytes"] == geometry(record["snapshot"]),
            "wrong number of frames")
    lines = job["raw"].splitlines()
    end = 2 + len(SCENARIOS)*4
    require(len(lines) == end + len(SCENARIOS)*8 + 1, "incomplete schedule")
    common = "\n".join(lines[:end] + lines[-1:]) + "\n"
    stats = parse(common, record["snapshot"])
    if graph == pos_stream.WD:
        require(stats["capacity"]["predicates"] == pos_stream.WD_PREDICATES,
                "unexpected predicate count")
    forecast = lines[end:-1]
    for i, name in enumerate(SCENARIOS):
        for j, k in enumerate((0, 1, 2, 4, 8, 16, 32)):
            prefix = f"pos_buffers scenario={name} slots={k} "
            require(forecast[i*8+j].startswith(prefix), "unknown forecast")
        require(forecast[i*8+7].startswith(f"pos_choice scenario={name} "), "missing choice")
    return common, lines[1:end-1] + forecast + lines[-1:]


def capture(release, snapshot, directory, graph):
    release, snapshot = release.resolve(strict=True), snapshot.resolve(strict=True)
    require(not directory.resolve().is_relative_to(snapshot), "output inside snapshot")
    record = dict(version=VERSION, graph=graph, host=pos_stream.host())
    directory.mkdir()
    with (directory / "receipt.json").open("x") as output:
        try:
            record["revision"] = (release / "revision").read_text().strip()
            require(record["revision"] == REVISION, "unexpected Rust source")
            binary = release / "pos_audit"
            record["binary_sha256"] = pos_stream.digest(binary.read_bytes())
            record["snapshot"] = pos_stream.inventory(snapshot)
            pos_stream.require_snapshot(record["snapshot"], graph)
            before = [(snapshot / k).stat() for k in pos_stream.WD_FILES]
            measure(binary, snapshot, directory, record)
            after = [(snapshot / k).stat() for k in pos_stream.WD_FILES]
            for a, b in zip(before, after):
                require(os.path.samestat(a, b) and a.st_mtime_ns == b.st_mtime_ns
                        and a.st_ctime_ns == b.st_ctime_ns, "snapshot changed")
            require(record["snapshot"] == pos_stream.inventory(snapshot), "inventory changed")
            record["stable"] = True
            check(record)
            return record["journal"]
        except Exception as exc:
            record["failure"] = type(exc).__name__
            raise
        finally:
            output.write(json.dumps(record, indent=2, sort_keys=True) + "\n")


def verify(directory, executable, baseline):
    record = json.loads((directory / "receipt.json").read_bytes())
    common, expected = check(record)
    if baseline:
        first = json.loads(baseline.read_bytes())
        pos_stream.verify(first)
        require(first["snapshot"] == record["snapshot"] and first["graph"] == record["graph"]
                and first["run"]["raw"] == common, "baseline changed")
    path = directory / "frames.gz"
    require(fingerprint(path) == record["journal"]["gzip"], "gzip digest mismatch")
    digest = sha256()
    rows = record["snapshot"]["rows"]
    with subprocess.Popen([executable, str(rows)], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as child:
        for data in unpack(path, geometry(record["snapshot"])):
            child.stdin.write(data)
            digest.update(data)
        child.stdin.close()
        result = child.stdout.read(LOG_LIMIT + 1)
        require(len(result) <= LOG_LIMIT and child.wait() == 0, "frame replay failed")
    require(digest.hexdigest() == record["journal"]["raw"]["sha256"], "frame digest mismatch")
    require(result.decode("ascii").splitlines() == expected, "frame reconstruction mismatch")
    return dict(graph=record["graph"], rows=rows, verified_lines=len(expected),
                compared_baseline=bool(baseline),
                choices=[s for s in expected if s.startswith("pos_choice ")])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    task = sub.add_parser("run")
    task.add_argument("release", type=Path)
    task.add_argument("snapshot", type=Path)
    task.add_argument("directory", type=Path)
    task.add_argument("--control", choices=pos_stream.CONTROLS)
    task = sub.add_parser("verify")
    task.add_argument("directory", type=Path)
    task.add_argument("replay", type=Path)
    task.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    if args.command == "run":
        result = capture(args.release, args.snapshot, args.directory, args.control or pos_stream.WD)
    else:
        result = verify(args.directory, args.replay.resolve(strict=True), args.baseline)
    print(json.dumps(result, indent=2, sort_keys=True))
