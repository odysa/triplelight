"""Run ordered and bag checks on native stores and independently verified images."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from run_queries import canonical
from matrix import ABLATIONS, PRIMARY, options, engine
from worker import Worker
from workload import digest

BIN = {"ids": "wdbench-ids", "owned": "wdbench-owned", "http": "triplelight"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def save(path, obj):
    with path.open("x") as f:
        print(json.dumps(obj, sort_keys=True, separators=(",", ":")), file=f)


def read(path):
    return json.loads(path.read_bytes())


def write(log, obj):
    print(json.dumps(obj, sort_keys=True, separators=(",", ":")), file=log, flush=True)


def environment(scratch, args, trace, folder):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("TL_", "TRIPLELIGHT_", "RAYON_"))
    }
    env.update(
        RAYON_NUM_THREADS="1",
        TRIPLELIGHT_HOST="127.0.0.1",
        TRIPLELIGHT_SCRATCH_DIR=scratch,
    )
    if args.strategy != "default":
        env.update(TL_CRJ=args.strategy)
    if args.degrees:
        env.update(TL_CRJ_DEGREES="1")
    if args.sweep != "off":
        env.update(TL_CRJ_SWEEP=args.sweep)
    if args.factor != "off":
        env.update(TL_CRJ_FACTOR=args.factor)
    if args.frames != "off":
        env.update(TL_CRJ_FRAME=args.frames)
    if args.window != "off":
        env.update(TL_RELATION_WINDOW=args.window)
    if trace:
        # Native traces only append to a fresh log supplied by the harness.
        for name in ("paths.jsonl", "memory.jsonl", "factor.jsonl"):
            (folder / name).touch(exist_ok=False)
        env.update(
            TL_CRJ_LOG=str(folder / "paths.jsonl"),
            TL_MEMORY_LOG=str(folder / "memory.jsonl"),
            TL_CRJ_FACTOR_LOG=str(folder / "factor.jsonl"),
        )
    return env


def image(args, arm):
    name = arm if args.image_start is None else f"{args.image_start:02}-{arm}"
    return args.images / name / "image"


def command(worker, arm, mode, folder, args, trace, scratch):
    if mode == "http":
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            worker.port = sock.getsockname()[1]
    if arm == "native":
        if mode != "http":
            return worker.pipe_command()
        return [
            worker.binary,
            "serve",
            args.store,
            str(worker.port),
            "--disk",
            "--no-stats",
            f"--cache-mb={args.cache_mb}",
            f"--query-memory-mb={args.memory_mb}",
            f"--query-timeout={args.timeout}",
        ]
    if mode == "http":
        interface = dict(surface="http", port=worker.port)
    else:
        interface = dict(
            surface="embedded",
            mode=mode,
            max_rows=args.max_rows,
            max_bytes=args.max_bytes,
        )
        if trace:
            interface["trace"] = str(folder / "trace.jsonl")
    spec = dict(
        terms=str(args.output / "terms"),
        receipt=str(args.base / "native.json"),
        startup=str(folder / "startup.json"),
        worker=interface,
        memory_mib=args.memory_mb,
        timeout_ms=1000 * args.timeout,
    )
    config = Path(scratch) / "config.json"
    save(config, spec)
    return [worker.binary, engine(arm), "sparql", image(args, arm), config]


def check(row, body, case, folder):
    if row["status"] != "ok":
        return
    try:
        row["answer"] = canonical(body, case["ordered"])
        if case["status"] != "ok":
            row["status"] = "no_reference"
        elif row["answer"] != case["typed"]:
            row["status"] = "mismatch"
    except (ValueError, TypeError, KeyError, AttributeError):
        row["status"] = "malformed"
    if row["status"] != "ok":
        (folder / f"{row['slot']}.body").write_bytes(body)


def run(args, arm, mode, folder, tasks, trace):
    folder.mkdir()
    binary = (
        args.native / ("wdbench-probe" if trace else BIN[mode])
        if arm == "native"
        else args.trial
    )
    startup = dict(
        arm=arm,
        settings=options(arm),
        mode=mode,
        binary=digest(binary),
        diagnostics=trace,
        strategy=args.strategy,
    )
    if arm != "native":
        startup["image"] = digest(image(args, arm))
    worker = None
    outcomes = []
    with (
        (folder / "requests.jsonl").open("x") as log,
        (folder / "child.log").open("xb") as err,
    ):
        with TemporaryDirectory() as scratch:
            worker = Worker(mode, binary, args, scratch)
            cmd = command(worker, arm, mode, folder, args, trace, scratch)
            worker.starts = 1
            env = environment(scratch, args, trace, folder)
            env.update(options(arm))
            start = perf_counter_ns()
            try:
                stream = subprocess.PIPE if mode != "http" else subprocess.DEVNULL
                worker.proc = subprocess.Popen(
                    cmd, env=env, stdin=stream, stdout=stream, stderr=err
                )
                worker.await_ready()
                startup.update(status="ready", ns=perf_counter_ns() - start)
            except Exception as error:
                startup.update(status="startup_failed", reason=type(error).__name__)
                worker.stop()
            save(folder / "launch.json", startup)
            try:
                for i, (text, case) in enumerate(tasks):
                    row = dict(slot=i, label=case["label"])
                    if worker.proc is None or worker.proc.poll() is not None:
                        row["status"] = "unavailable"
                    else:
                        result, body = worker.ask(text)
                        row.update(result)
                        check(row, body, case, folder)
                    write(log, row)
                    outcomes.append(row["status"])
            finally:
                worker.stop()
    return Counter(outcomes)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("base", "suite", "images", "trial", "native", "output"):
        p.add_argument(arg, type=Path)
    p.add_argument(
        "--arms",
        nargs="+",
        default=["native", "A", "D", "E", "F"],
        choices=PRIMARY + ABLATIONS,
    )
    p.add_argument("--image-start", type=int)
    p.add_argument("--modes", nargs="+", choices=BIN, default=list(BIN))
    p.add_argument(
        "--strategy", choices=("default", "paired", "meeting"), default="default"
    )
    p.add_argument("--degrees", action="store_true")
    p.add_argument("--sweep", choices=("off", "row", "column", "auto"), default="off")
    p.add_argument(
        "--factor",
        choices=(
            "off",
            "1",
            "cells",
            "matching",
            "two",
            "two_matched",
            "retire",
            "hub",
        ),
        default="off",
    )
    p.add_argument("--frames", choices=("off", "carry", "packed"), default="off")
    p.add_argument(
        "--window", choices=("off", "tiny", "wide", "adaptive"), default="off"
    )
    p.add_argument("--timeout", type=int, default=10)
    p.add_argument("--memory-mb", type=int, default=128)
    p.add_argument("--diagnostics", action="store_true")
    p.add_argument("--trace-native", action="store_true")
    args = p.parse_args()
    require(args.image_start is None or args.image_start >= 0, "negative image start")
    require(
        len(args.arms) == len(set(args.arms))
        and len(args.modes) == len(set(args.modes)),
        "duplicate run",
    )
    require(
        args.window == "off" or args.frames != "off", "retained frames require access"
    )
    args.cache_mb, args.grace, args.startup_timeout = 128, 4, 120
    args.max_rows, args.max_bytes = 250000, 16 << 20
    args.store = args.base / "db"
    manifest = read(args.suite / "manifest.json")
    queries = read(args.suite / "queries.json")
    require(manifest["nt"] == digest(args.base / "graph.nt"), "reference dataset")
    args.expected_triples = manifest["triples"]
    require(
        args.expected_triples == read(args.base / "native.json")["rows"],
        "wrong number of triples",
    )
    tasks = []
    for case in manifest["cases"]:
        text = queries[case["label"]].encode()
        require(
            b"\n" not in text and sha256(text).hexdigest() == case["sha256"],
            "query changed",
        )
        tasks.append((text, case))
    require(
        len(tasks) == len(queries) == len({c["label"] for _, c in tasks}),
        "scope changed",
    )
    args.output.mkdir()
    terms = args.output / "terms"
    terms.mkdir()
    for name in ("MANIFEST", "dictionary.unified"):
        shutil.copyfile(args.store / name, terms / name)
    plan = [(a, m, False) for a in args.arms for m in args.modes]
    if args.diagnostics:
        plan.extend(
            (a, "ids", True) for a in args.arms if args.trace_native or a != "native"
        )
    save(
        args.output / "plan.json",
        dict(
            plan=plan,
            image_start=args.image_start,
            strategy=args.strategy,
            factor=args.factor,
            frames=args.frames,
            window=args.window,
            timeout=args.timeout,
            degrees=args.degrees,
            sweep=args.sweep,
            memory_mb=args.memory_mb,
            max_rows=args.max_rows,
            max_bytes=args.max_bytes,
            cache_mb=args.cache_mb,
            manifest=digest(args.suite / "manifest.json"),
            native_revision=(args.native / "revision").read_text().strip(),
            native=digest(args.base / "native.json"),
        ),
    )
    totals = Counter()
    for i, (arm, mode, trace) in enumerate(plan):
        outcomes = run(args, arm, mode, args.output / str(i), tasks, trace)
        totals.update(outcomes)
        print(i, arm, mode, trace, dict(outcomes), flush=True)
    save(args.output / "complete.json", totals)
    require(totals == {"ok": len(tasks) * len(plan)}, "answer check failed")


if __name__ == "__main__":
    main()
