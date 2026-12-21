"""Run a single active embedded worker. Save every frame and all late failures."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
import time
import traceback
from types import SimpleNamespace

from embedded_packet import FROZEN, MODES, digest, executions, original, plan, require, selections, settings, slots
from collect import boot, emit
from local_engines import load
from local_meter import Guard, clean_env, files, reap
from protocol import typed
from worker import Worker, deadline


def binaries(folder):
    checks = {name: value for value, name in map(str.split, (folder / "checksums").read_text().splitlines())}
    expected = {name: digest(folder / name) for name in ("revision", *(f"wdbench-{k}" for k in MODES))}
    require(expected == checks and (folder / "revision").read_text().strip() == plan()["revision"], "worker pin")
    return expected


class Traces:
    def __init__(self, logs):
        self.paths = {"TL_REPR_LOG": logs / "repr.jsonl", "TL_CRJ_LOG": logs / "crj.jsonl"}
        self.positions = {k: 0 for k in self.paths}

    def delta(self):
        result = {}
        for k, path in self.paths.items():
            if not path.exists():
                continue
            with path.open("rb") as stream:
                stream.seek(self.positions[k])
                values = list(map(json.loads, stream))
                self.positions[k] = stream.tell()
                if values:
                    result[k] = values
        return result


def request(worker, body_root, text, spec):
    record, body = worker.ask(text.encode())
    if body is not None:
        sha = sha256(body).hexdigest()
        output = body_root / sha
        if not output.exists():
            with output.open("xb") as stream:
                stream.write(body)
        record.update(wire_sha256=sha, bytes=len(body), **typed(body, spec, False))
    return record


def close(worker, metrics):
    process = worker.proc
    try:
        if process is not None and process.returncode is None:
            process.stdin.close()
            with deadline(8):
                reap(process, metrics, True)
    finally:
        worker.stop()


def segment(args, stream, specs, texts, limits, tag, work, folder, blocked):
    mode, stage, arm = tag["mode"], tag["stage"], tag["arm"]
    info = SimpleNamespace(**limits)
    worker = Worker(mode, args.embedded / f"wdbench-{mode}", info, str(work / "tmp"))
    keys = slots(specs, traced=stage == 2)
    traces = Traces(folder) if stage == 2 else None
    env = clean_env(work, settings(arm))
    if traces:
        env.update(traces.paths)
    metrics, done = {}, 0
    emit(stream, event="start", **tag, epoch_ns=time.time_ns())
    if not blocked:
        try:
            with Guard(work, continuing=True) as guard, (folder / "worker.log").open("xb") as errors:
                metrics["scratch"] = guard.metrics
                start = time.perf_counter_ns()
                try:
                    worker.start(environment=env, stderr=errors)
                    metrics["startup_ns"] = time.perf_counter_ns() - start
                    for phase, label in keys:
                        guard.check()
                        row = request(worker, args.output / "bodies", texts[label], specs[label])
                        if traces:
                            row["decisions"] = traces.delta()
                        emit(stream, event="answer", phase=phase, label=label, rank=done, **row)
                        done += 1
                        if row.get("aborted"):
                            blocked = row["status"]
                            break
                finally:
                    close(worker, metrics)
                    metrics["elapsed_ns"] = time.perf_counter_ns() - start
        except Exception as exc:
            blocked = type(exc).__name__
            (folder / "worker.error").write_text(traceback.format_exc())
    for phase, label in keys[done:]:
        emit(stream, event="answer", phase=phase, label=label, rank=done, status="unattempted", cause=blocked)
        done += 1
    emit(stream, event="finish", **tag, metrics=metrics, blocked=blocked, epoch_ns=time.time_ns())
    print(tag, blocked, metrics.get("elapsed_ns"), flush=True)


def campaign(args, stream, scale, work, header):
    data, specs, texts = selections(scale)
    nt = args.panel / f"{scale}.nt"
    require(digest(nt) == data["nt"] and boot() == header["boot"], "graph or boot changed")
    logs = args.output / scale
    logs.mkdir()
    (work / "tmp").mkdir()
    metrics, blocked = {}, None
    try:
        with Guard(work) as guard:
            metrics["scratch"] = guard.metrics
            load(args, "candidate", nt, work, logs, metrics, guard)
            metrics["store"] = files(work / "db")
            require(metrics["snapshot"] == original(scale), "HTTP snapshot differs")
            guard.check()
    except Exception as exc:
        blocked = type(exc).__name__
        (logs / "build.error").write_text(traceback.format_exc())
    emit(stream, event="build", scale=scale, metrics=metrics, blocked=blocked, epoch_ns=time.time_ns())
    limits = dict(store=work / "db", cache_mb=header["cache_mib"], memory_mb=header["memory_mib"],
                  timeout=header["timeout"], max_rows=header["max_rows"], max_bytes=header["max_bytes"],
                  expected_triples=data["triples"], grace=22, startup_timeout=60)
    for n, case in enumerate(executions(scale)):
        folder = logs / str(n)
        folder.mkdir()
        segment(args, stream, specs, texts, limits, dict(case, scale=scale), work, folder, blocked)
    require(digest(nt) == data["nt"] and boot() == header["boot"], "graph or boot changed")


def run(args):
    args.output.mkdir(mode=0o700)
    (args.output / "bodies").mkdir()
    header = dict(plan(), boot=boot(), start_ns=time.time_ns(), platform=platform.platform(),
                  workers=binaries(args.embedded), binary=digest(args.candidate / "triplelight"),
                  code=digest(Path(__file__)), packet=digest(Path(__file__).with_name("embedded_packet.py")))
    with (args.output / "raw.jsonl").open("x") as stream:
        emit(stream, event="header", **header)
        for scale in FROZEN:
            with TemporaryDirectory(dir=args.output) as folder:
                campaign(args, stream, scale, Path(folder), header)
        require(binaries(args.embedded) == header["workers"] and
                digest(args.candidate / "triplelight") == header["binary"], "binary changed")
        emit(stream, event="complete", boot=boot(), end_ns=time.time_ns())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("panel", "candidate", "embedded", "output"):
        parser.add_argument(name, type=lambda path: Path(path).resolve())
    run(parser.parse_args())
