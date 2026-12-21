#!/usr/bin/env python3
"""Replay every bounded POS writer over the frozen, independent physical input snapshots."""
import argparse
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import time

from output_schedule import SLOTS
from pos_stream import CONTROLS, digest, host, inventory
from stream_certificate import require

REVISION = "7089b339db8e7ff73c6514383270344372c74eb8"
VERSION = "pos-buffers-v1"
ENTRY = "disk_index::transpose::stream::schedule::tests::physical_control"
SETTINGS = {"local-ordered": ("transpose", None), "ordered": ("share", None),
            "light-ordered": ("share", (100, 256)), "heavy-ordered": ("share", (1000, 64))}
MODES = ("off", *map(str, SLOTS), "auto")
VECTORS = ("pages", "adjacent", "preserve")
EXTENTS = ("first", "dyadic", "deferred")


def cases(modes=MODES):
    for graph in CONTROLS:
        for case in SETTINGS:
            for mode in modes:
                yield dict(graph=graph, case=case, mode=mode)


def identify(binary, stores):
    return dict(binary=digest(binary.read_bytes()), hardware=host(),
                snapshots={graph: inventory(path) for graph, path in stores.items()})


def run(binary, source, scratch, system, graph, case, mode, copies=False, timing=False):
    target = scratch / f"{graph}-{case}-{mode}"
    share, price = SETTINGS[case]
    env = dict(PATH=os.defpath, LC_ALL="C", RUST_TEST_THREADS="1", TL_SHARED_POS=share,
               TL_POS_BUFFERS=mode, TL_POS_TEST_SOURCE=str(source), TL_POS_TEST_OUTPUT=str(target))
    if mode in VECTORS + EXTENTS:
        env.update(TL_POS_BUFFERS="pool", TL_POS_VECTOR=mode)
        if timing:
            env["TL_POS_VECTOR_TIMING"] = "1"
    if price:
        env.update(TL_POS_WEIGHT=str(price[0]), TL_POS_CALL_BYTES=str(price[1]))
    if graph.endswith("-v6"):
        env["TL_ADAPTIVE"] = "all"
    if copies:
        env["TL_POS_COPY_TRACE"] = "1"
    start = time.monotonic_ns()
    with subprocess.Popen([binary, "--exact", ENTRY, "--ignored", "--nocapture"], env=env,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT) as child:
        raw = child.stdout.read().decode("utf-8", "replace")
        _, status, usage = os.wait4(child.pid, 0)
        child.returncode = os.waitstatus_to_exitcode(status)
    elapsed = time.monotonic_ns() - start
    scale = 1024 if system == "Linux" else 1
    lines = re.findall(r"\bpos_(?:stream|cost|placement|price|buffers|choice|writes"
                       r"|pool|baseline|copies|emitted|vector|vector_time) .+", raw)
    files = {}
    for path in sorted(target.iterdir()) if target.exists() else []:
        files[path.name] = dict(bytes=path.stat().st_size, sha256=sha256(path.read_bytes()).hexdigest())
    record = dict(returncode=child.returncode, wall_ns=elapsed, events=lines, files=files,
                  peak_rss_bytes=scale * usage.ru_maxrss, user_s=usage.ru_utime,
                  sys_s=usage.ru_stime, block_in=usage.ru_inblock, block_out=usage.ru_oublock)
    if child.returncode or "test result: ok. 1 passed" not in raw:
        record["failure"] = raw
    return record


def trial(args, *, pin=REVISION, version=VERSION, modes=MODES, copies=False, timing=False):
    directory = args.stores.resolve(strict=True)
    stores = {k: directory / k / "independent/db" for k in CONTROLS}
    require(not args.scratch.resolve().is_relative_to(directory) and
            not args.output.resolve().is_relative_to(directory), "output in physical controls")
    release = args.release.resolve(strict=True)
    binary = release / "pos_buffer_test"
    revision = (release / "revision").read_text().strip()
    require(revision == pin, "wrong measured source")
    args.scratch.mkdir()
    before = identify(binary, stores)
    with args.output.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as log:
        def emit(data):
            log.write((json.dumps(data, separators=(",", ":")) + "\n").encode())
            log.flush()

        emit(dict(kind="setup", version=version, revision=revision, **before))
        failed = 0
        for tags in cases(modes):
            try:
                result = run(binary, stores[tags["graph"]], args.scratch,
                             before["hardware"]["system"], **tags, copies=copies, timing=timing)
                failed += int("failure" in result)
                emit(dict(kind="output", **tags, **result))
            except Exception as exc:
                failed += 1
                emit(dict(kind="failure", **tags, error=type(exc).__name__))
        stable = before == identify(binary, stores)
        emit(dict(kind="complete", stable=stable, failed=failed))
        require(stable and not failed, "physical writer trial failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("release", "stores", "scratch", "output"):
        parser.add_argument(key, type=Path)
    trial(parser.parse_args())
