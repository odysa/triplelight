#!/usr/bin/env python3
"""Build, verify and charge the frozen POS controls in isolated fresh directories."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import threading
import time

from check_comparison import layout, require
from plan import LIMITS, TRIPLES
import pos_files
import pos_plan as plan
from progress_trial import check_answer, diagnose
from worker import session


def identifiers(release):
    return {name: layout.sha256(release / name) for name in layout.EXECUTABLES}


def build(root, source, binary, arm):
    """Observe resource and cost ledgers from the same process without storing paths."""
    scratch = threading.Event()
    command = [binary, "build-disk", source, root / "db", "--orders=4", "--build-external",
               f"--parallel-load={plan.BUILD['workers']}",
               f"--build-memory-mb={plan.BUILD['memory_mib']}"]
    with ThreadPoolExecutor(max_workers=1) as pool, tempfile.TemporaryFile() as output:
        monitor = pool.submit(layout.monitor, root, plan.BUILD["interval_ms"], scratch)
        try:
            start = time.perf_counter_ns()
            with subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT) as proc:
                try:
                    _, status, usage = os.wait4(proc.pid, 0)
                except BaseException:
                    proc.kill()
                    raise
                elapsed = time.perf_counter_ns() - start
                proc.returncode = os.waitstatus_to_exitcode(status)
        finally:
            scratch.set()
        output.seek(0)
        raw = output.read()
        events = [line for line in raw.decode(errors="replace").splitlines()
                  if line.startswith(("pos_cost ", "pos_output "))]
    row = dict(kind="build", arm=arm, returncode=proc.returncode, wall_ns=elapsed, events=events,
               rss=usage.ru_maxrss * (1 if platform.system() == "Darwin" else 1024),
               cpu_s=usage.ru_utime + usage.ru_stime, **monitor.result())
    if proc.returncode:
        return dict(row, log_sha256=sha256(raw).hexdigest())
    row["verify"] = layout.measure(arm, [binary, "verify", root / "db", f"--scratch={root}"])
    return dict(row, files=layout.store_files(root / "db", 4))


def execute(release, work, stores, emit):
    texts, expected = plan.queries()
    for mode, arm, reader in plan.requests():
        args = argparse.Namespace(store=stores[arm], expected_triples=TRIPLES, **LIMITS)
        settings = dict(plan.READERS[reader])
        if mode == "diagnostic":
            settings["TL_PACKED_TRACE"] = "1"
        with layout.controls("off", "off", work, settings):
            if mode == "diagnostic":
                diagnose(args, release, "controls", arm, {q: s.decode() for q, s in texts.items()},
                         expected, emit, sequence=plan.cells())
                continue
            binary = release / ("triplelight" if mode == "http" else "wdbench-ids")
            with session(mode, binary, args) as worker:
                worker.start()
                pid = worker.proc.pid
                for cycle, query in plan.cells():
                    result, body = worker.ask(texts[query])
                    check_answer(result, body, expected[query])
                    emit(dict(result, kind="query", arm=arm, mode=mode, reader=reader, query=query,
                              cycle=cycle))
                    require(result["status"] == "ok" and worker.proc is not None and worker.proc.pid == pid,
                            "wrong result or unexpected worker restart")


def run(args, emit):
    graph, codec = args.graph, args.codec
    require((graph, codec) in plan.PANELS, "unsupported panel")
    revision = (args.release / "revision").read_text().strip()
    require(revision == plan.REVISION, "unexpected executable source")
    source, count = plan.GRAPHS[graph]
    require(source == layout.sha256(args.source), "input digest")
    boot = layout.boot_id()
    binaries = identifiers(args.release)
    emit(dict(kind="setup", version=plan.VERSION, revision=revision, binaries=binaries,
              boot_sha256=sha256(boot.encode()).hexdigest(), system=platform.system(),
              machine=platform.machine(), kernel=platform.release(), graph=graph,
              source=source, count=count, codec=codec, build=plan.BUILD,
              timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
    args.work.mkdir()
    stores, files = {}, {}
    for arm in plan.ARMS:
        print(graph, codec, arm, flush=True)
        require(layout.boot_id() == boot, "boot changed during ingestion")
        require(shutil.disk_usage(args.work).free >= args.min_free_gib << 30, "free disk guard")
        root = args.work / arm
        root.mkdir()
        share, settings = plan.settings(arm)
        with layout.controls(share, "all" if codec == "v6" else "off", root,
                             dict(settings, TL_FAST_V5="0")):
            row = build(root, args.source, args.release / "triplelight", arm)
        emit(row)
        require(row["returncode"] == 0, "failed build")
        stores[arm] = root / "db"
        files[arm] = row["files"]
    if graph == "synthetic":
        print(graph, codec, "query", flush=True)
        execute(args.release, args.work, stores, emit)
    print(graph, codec, "audit", flush=True)
    emit(dict(kind="audit", **pos_files.audit(stores, files, count)))
    require(layout.boot_id() == boot and layout.sha256(args.source) == source
            and identifiers(args.release) == binaries, "boot, graph or executable changed")
    emit(dict(kind="complete"))


def trial(args):
    os.environ["RAYON_NUM_THREADS"] = str(plan.BUILD["workers"])
    digest = sha256()
    with args.output.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as log:
        def emit(row):
            body = (json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n").encode()
            digest.update(body)
            log.write(body)
            log.flush()

        try:
            run(args, emit)
        except BaseException as exc:
            emit(dict(kind="error", exception=type(exc).__name__))
            raise
    print("jsonl_sha256", digest.hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("release", "source", "work", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("graph", choices=plan.GRAPHS)
    parser.add_argument("codec", choices=("v5", "v6"))
    parser.add_argument("--min-free-gib", type=int, default=0)
    trial(parser.parse_args())
