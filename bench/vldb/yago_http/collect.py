"""Run one local YAGO diagnostic. Keep every assigned slot, including blocked work."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
import time
import traceback

from local_engines import TIMEOUT, load, serve, tools
from local_meter import ADMISSION, Guard, RESERVE, STOP, files
from protocol import FROZEN, names, policy, registered, request, require, schedule
from positive_packets import digest
from peers import BODY_LIMIT, REQUEST_SECONDS
from storage import boot_id


def boot():
    return sha256(boot_id().encode()).hexdigest()


def emit(stream, **fields):
    print(json.dumps(fields, sort_keys=True, separators=(",", ":")), file=stream, flush=True)


def header(args):
    for scale in FROZEN:
        data, _, _ = registered(scale)
        require(digest(args.panel / f"{scale}.nt") == data["nt"], "YAGO input mismatch")
    return dict(format="yago-local-http-v1", boot=boot(), platform=platform.system(), release=platform.release(),
                machine=platform.machine(), python=sys.version.split()[0], tools=tools(args),
                panel=FROZEN, policy=policy(), reserve=RESERVE, admission=ADMISSION, stop=STOP,
                body_limit=BODY_LIMIT, query_seconds=TIMEOUT, drain_seconds=REQUEST_SECONDS,
                driver=args.driver, start_ns=time.time_ns())


def capture(args, engine, root, logs, stream, scale, guard, specs, texts, arm, blocked):
    """One timed exchange per attempted slot. The collector never retries a request."""
    keys = list(schedule(specs))
    state = dict(scale=scale, subject=engine, arm=arm)
    stats, windows = {}, {}
    done = 0
    counts = Counter()

    def save(phase, key, data):
        nonlocal done
        emit(stream, event="answer", **state, rank=done, phase=phase, label=key, **data)
        done += 1
        counts[data["status"]] += 1

    emit(stream, event="start", **state, epoch_ns=time.time_ns())
    if not blocked:
        try:
            guard.check()
            with serve(args, engine, arm, root, logs, stats) as url:
                current, started = None, 0
                for phase, label in keys:
                    guard.check()
                    if current != phase:
                        if current:
                            windows[current] = time.perf_counter_ns() - started
                        current, started = phase, time.perf_counter_ns()
                    row = request(url, engine, specs[label], texts[label], args.output / "bodies")
                    save(phase, label, row)
                    if row["status"] in {"timeout", "cache_error"}:
                        blocked = row["status"]
                        break
                windows[current] = time.perf_counter_ns() - started
        except Exception as exc:
            blocked = type(exc).__name__
            (logs / f"{arm}.error").write_text(traceback.format_exc())
    for phase, key in keys[done:]:
        save(phase, key, dict(status="unattempted", cause=blocked))
    emit(stream, event="finish", **state, counts=counts, blocked=blocked, stats=stats, windows_ns=windows,
         epoch_ns=time.time_ns())
    print(scale, arm, dict(counts), blocked, flush=True)


def stage(args, stream, scale, engine):
    data, specs, texts = registered(scale)
    graph = args.panel / f"{scale}.nt"
    logs = args.output / f"{scale}-{engine}"
    logs.mkdir()
    state = dict(scale=scale, subject=engine)
    metrics, blocked = {}, None
    with TemporaryDirectory(dir=args.output, prefix="scratch-") as directory:
        work = Path(directory)
        (work / "tmp").mkdir()
        guard = None
        try:
            require(digest(graph) == data["nt"], "different graph before ingestion")
            with Guard(work) as guard:
                load(args, engine, graph, work, logs, metrics, guard)
                metrics["store"] = files(work / "db")
                require(metrics["store"]["files"] > 0, "no physical index")
                guard.check()
        except Exception as exc:
            blocked = type(exc).__name__
            (logs / "build.error").write_text(traceback.format_exc())
        if guard:
            metrics["scratch"] = guard.metrics
        emit(stream, event="build", **state, metrics=metrics, blocked=blocked, epoch_ns=time.time_ns())
        print(scale, engine, "build", metrics.get("store"), blocked, flush=True)
        for arm in names(scale, engine):
            query_guard = None
            if not blocked:
                try:
                    query_guard = Guard(work, continuing=True)
                except ValueError:
                    blocked = "scratch"
            if query_guard:
                with query_guard:
                    capture(args, engine, work, logs, stream, scale, query_guard, specs, texts, arm, blocked)
            else:
                capture(args, engine, work, logs, stream, scale, None, specs, texts, arm, blocked)
            emit(stream, event="meter", **state, arm=arm, scratch=query_guard.metrics if query_guard else None)
    require(digest(graph) == data["nt"], "graph changed during run")


def run(args):
    args.output.mkdir(mode=0o700)
    (args.output / "bodies").mkdir()
    plan = header(args)
    with (args.output / "raw.jsonl").open("x") as stream:
        emit(stream, event="header", **plan)
        for scale in FROZEN:
            for engine in names(scale):
                require(boot() == plan["boot"], "changed boot")
                stage(args, stream, scale, engine)
        require(boot() == plan["boot"] and tools(args) == plan["tools"], "subject changed")
        emit(stream, event="complete", boot=plan["boot"], end_ns=time.time_ns())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--driver", required=True)
    for name in ("panel", "native", "candidate", "classpath", "output"):
        parser.add_argument("--" + name, type=lambda path: Path(path).resolve(), required=True)
    run(parser.parse_args())
