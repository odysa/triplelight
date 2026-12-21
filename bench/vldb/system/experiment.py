#!/usr/bin/env python3
"""Run a registered experiment in a fresh directory. See experiment.md."""
import argparse
from dataclasses import dataclass
from hashlib import sha256 as digest
import json
import os
from pathlib import Path
import platform
import re
import tempfile
import time
from types import SimpleNamespace

import fixtures
import layout_trials as layout
from storage import boot_id, sha256
from worker import session, Worker
import bursts
from observation import Answers, condition, process, require, residency
from system_plan import BUILD, POLICIES, PANEL, MODES, PRIMARY, campaign, requests

BINARIES = {"ids": "wdbench-ids", "owned": "wdbench-owned", "http": "triplelight"}
LOGS = {"planner": "TL_REPR_LOG", "paths": "TL_CRJ_LOG", "factors": "TL_CRJ_FACTOR_LOG",
        "memory": "TL_MEMORY_LOG"}
LIMITS = dict(max_rows=1_000_000, max_bytes=128 << 20, grace=5, startup_timeout=60)


def save(path, record):
    with path.open("x") as out:
        print(json.dumps(record, sort_keys=True, indent=2), file=out)


def emit(stream, record):
    print(json.dumps(record, sort_keys=True, separators=(",", ":")), file=stream, flush=True)


def error(exc):
    return dict(status="failed", exception=type(exc).__name__, error=str(exc)[:2048])


def options():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("main", type=Path)
    p.add_argument("candidate", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--family", choices=fixtures.TRAIN_FAMILIES + fixtures.HELD_FAMILIES, required=True)
    p.add_argument("--size", type=int, required=True)
    p.add_argument("--panels", choices=PANEL, nargs="+", default=["reference", "cross"])
    p.add_argument("--modes", choices=MODES, nargs="+", default=MODES)
    p.add_argument("--builders", type=int, default=4)
    p.add_argument("--build-memory", type=int, default=512)
    p.add_argument("--interval", type=int, default=2)
    p.add_argument("--threads", type=int, default=1)
    p.add_argument("--cache-mb", type=int, default=128)
    p.add_argument("--memory-mb", type=int, default=128)
    p.add_argument("--timeout", type=int, default=10)
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--iterations", type=int, default=12)
    p.add_argument("--clients", type=int, choices=(1, 4), nargs="+", default=[1, 4])
    p.add_argument("--no-diagnostics", dest="diagnostics", action="store_false")
    p.add_argument("--smoke", action="store_true", help="skip Linux counters, no cache or timing claims")
    p.add_argument("--scratch", type=Path)
    p.add_argument("--salt", help="fresh, public held-out salt")
    p.add_argument("--freeze", help="required SHA256 of the policy and releases for a held-out run")
    p.add_argument("--plan", action="store_true", help="export a schedule without executing an engine")
    args = p.parse_args()
    for labels in (args.modes, args.clients, args.panels):
        require(len(labels) == len(set(labels)), "duplicate labels")
    for key, value in vars(args).items():
        if type(value) is int:
            require(value > 0, f"positive integer required for {key}")
    require(args.smoke or platform.system() == "Linux", "require Linux for cache verification")
    require((args.family in fixtures.HELD_FAMILIES) == bool(args.salt), "wrong split")
    return args


def pin(release, files):
    revision = (release / "revision").read_text().strip()
    require(re.fullmatch("[0-9a-f]{40}", revision), "missing git revision")
    return dict(revision=revision, files={name: sha256(release / name) for name in sorted(files)})


def freeze(args):
    # Exclude only the dataset and output paths. The same hash is available
    # from the training plan and required before generating held fixtures.
    settings = {k: v for k, v in vars(args).items() if k not in (
        "main", "candidate", "output", "scratch", "family", "salt", "freeze", "plan")}
    files = {"triplelight", *(BINARIES[m] for m in args.modes)}
    if "throughput" in args.panels and set(args.modes) - {"http"}:
        files.add("wdbench-burst")
    main = pin(args.main, files)
    if args.diagnostics and set(args.panels) - {"throughput"}:
        files.add("wdbench-probe")
    candidate = pin(args.candidate, files)
    require(args.smoke or main["revision"] != candidate["revision"], "identical revision pins")
    root = Path(__file__).resolve().parent
    sources = [*root.glob("*.py"), root.parent / "storage.py", root.parent / "layout_trials.py",
               root.parent / "run_queries.py", root.parent / "layout_oracle.py",
               root.parent / "wdbench" / "worker.py", root.parent / "wdbench" / "framed.py"]
    spec = dict(settings=settings | LIMITS, main=main, candidate=candidate, builds=BUILD,
                policies=POLICIES, panel=PANEL, code={str(p.relative_to(root.parent)): sha256(p) for p in sources})
    encoded = json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()
    fingerprint = digest(encoded).hexdigest()
    if args.salt or args.freeze:
        require(args.freeze == fingerprint, "the registered experiment has changed")
    return dict(format="system-run-v1", fingerprint=fingerprint, spec=spec)


def generate(args):
    registration = freeze(args)
    output = args.output.resolve()
    output.mkdir()
    save(output / "contract.json", registration)
    split = "held" if args.salt else "train"
    graph = output / "input"
    manifest = fixtures.generate(graph, args.family, args.size, split, args.salt)
    cases = {x["id"]: x for x in manifest["cases"]}
    launches = list(campaign(args.panels, args.modes, args.runs, cases, args.clients, args.iterations,
                             args.diagnostics))
    schedule = dict(launches=launches, manifest_sha256=sha256(graph / "manifest.json"), salt=args.salt,
                    fingerprint=registration["fingerprint"], boot=boot_id(), platform=platform.platform(),
                    cpus=sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None)
    save(output / "schedule.json", schedule)
    print(f"{registration['fingerprint']} {len(launches)} launches", flush=True)
    if args.plan:
        return
    queries = {q: (graph / "queries" / f"{q}.rq").read_bytes() for q in cases}
    for q, text in queries.items():
        require(b"\n" not in text and digest(text).hexdigest() == cases[q]["query_sha256"], "query changed")
    args.expected_triples = manifest["triples"]
    args.graph_sha256 = manifest["graph_sha256"]
    args.source = graph / "graph.nt"
    args.output = output
    (output / "answers").mkdir()
    (output / "logs").mkdir()
    with tempfile.TemporaryDirectory(dir=args.scratch, prefix="tl-system-") as scratch:
        with (output / "records.jsonl").open("x") as records:
            runner = Experiment(args, queries, Answers(output / "answers", cases), Path(scratch), records)
            for index, launch in enumerate(launches):
                require(boot_id() == schedule["boot"], "boot changed")
                runner.run(index, launch)
    require(boot_id() == schedule["boot"], "boot changed")
    save(output / "complete.json", dict(boot=boot_id(), launches=len(launches), files={
        str(path.relative_to(output)): sha256(path) for path in output.rglob("*") if path.is_file()}))


def worker_env(threads, policy, directory, probe):
    env = {k: v for k, v in os.environ.items()
           if k != "RAYON_NUM_THREADS" and not k.startswith(("TL_", "TRIPLELIGHT_"))}
    env.update(POLICIES[policy], RAYON_NUM_THREADS=str(threads))
    if probe:
        env.update(TL_PACKED_TRACE="1", TRIPLELIGHT_TRACE_PLAN="1")
        for key, variable in LOGS.items():
            path = directory / key
            path.touch(exist_ok=False)
            env[variable] = str(path)
    return env


def offsets(directory):
    return {name: (directory / name).stat().st_size for name in (*LOGS, "stderr")}


def completed_probe(directory, start, request, grace):
    """A large stdout frame can be readable before record() runs in Rust."""
    end = time.monotonic() + grace
    with (directory / "memory").open("rb") as stream:
        stream.seek(start)
        data = bytearray()
        while True:
            data.extend(stream.read())
            if data.endswith(b"\n"):
                require(json.loads(data)["request"] == request, "diagnostic sequence")
                return
            if time.monotonic() >= end:
                raise ValueError("incomplete diagnostic")
            time.sleep(0.001)


def binaries(args, launch):
    if launch["kind"] == "probe":
        return args.candidate / "wdbench-probe", Worker
    release = args.main if launch["layout"] == "main" else args.candidate
    if launch["kind"] == "throughput" and launch["mode"] != "http":
        return release / "wdbench-burst", bursts.BurstWorker
    return release / BINARIES[launch["mode"]], Worker


@dataclass
class Experiment:
    args: argparse.Namespace
    queries: dict
    answers: Answers
    scratch: Path
    stream: object

    def __post_init__(self):
        self.stores = {}

    def run(self, index, launch):
        emit(self.stream, dict(index=index, event="start", t_ns=time.monotonic_ns()))
        key = launch["half"], launch["layout"]
        result = {}
        try:
            if launch["kind"] == "build":
                target = self.scratch / str(index)
                target.mkdir()
                result["build"] = self.build(launch["layout"], target)
                self.stores[key] = target / "db"
            elif key in self.stores:
                self.observe(index, launch, self.stores[key], result)
            else:
                result.update(status="no_store")
        except Exception as exc:
            result.update(error(exc))
        result.setdefault("status", "complete")
        emit(self.stream, dict(index=index, event="end", t_ns=time.monotonic_ns(), **result))

    def build(self, name, directory):
        env = BUILD[name]
        share, adaptive = env.get("TL_SHARED_POS", "off"), env.get("TL_ADAPTIVE", "off")
        release = self.args.main if name == "main" else self.args.candidate
        require(sha256(self.args.source) == self.args.graph_sha256, "graph changed")
        with layout.controls(share, adaptive, directory, env | dict(RAYON_NUM_THREADS=str(self.args.builders))):
            return layout.build(self.args, directory, release, name, io_blocks=True)

    def observe(self, index, launch, store, result):
        probe = launch["kind"] == "probe"
        burst = launch["kind"] == "throughput"
        directory = self.args.output / "logs" / str(index)
        directory.mkdir()
        env = worker_env(self.args.threads, launch["policy"], directory, probe)
        limits = SimpleNamespace(**(vars(self.args) | LIMITS | dict(store=store, clients=launch.get("clients"))))
        binary, factory = binaries(self.args, launch)
        if not probe and not burst:
            result["before_open"] = condition(store, True, self.args.smoke)
        with session(launch["mode"], binary, limits, factory) as worker, (directory / "stderr").open("xb") as err:
            start = time.perf_counter_ns()
            worker.start(environment=env, stderr=err)
            result.update(startup_ns=time.perf_counter_ns() - start, pid=worker.proc.pid,
                          ready=process(worker, self.args.smoke))
            if not self.args.smoke:
                result["after_open"] = residency(store)
            if burst:
                self.throughput(index, launch, worker, store, result)
            else:
                self.serial(index, launch, worker, store, directory, result)
            result.update(final=process(worker, self.args.smoke))

    def serial(self, index, launch, worker, store, directory, result):
        probe = launch["kind"] == "probe"
        for slot, request in enumerate(requests(launch)):
            if request["cache"] == "warm" and not self.args.smoke:
                if "warm" not in result:
                    result["warm"] = condition(store, False, False)
                current = residency(store)
                require(current["resident"] == current["pages"], "warm pages lost")
            key = request["query"]
            start = offsets(directory) if probe else None
            response = worker.ask(self.queries[key])
            work = process(worker, self.args.smoke)
            sample = self.answers.check(key, response)
            if probe:
                if worker.proc is not None:
                    completed_probe(directory, start["memory"], slot + 1, LIMITS["grace"])
                sample.update(start_bytes=start, end_bytes=offsets(directory))
            elif not self.args.smoke and request["cache"] == "warm":
                sample.update(residency=current)
            emit(self.stream, dict(index=index, event="request", slot=slot, work=work, **request, **sample))
            if worker.proc is None or worker.proc.poll() is not None:
                result.update(status="worker_lost")
                return

    def throughput(self, index, launch, worker, store, result):
        condition(store, False, self.args.smoke)
        elapsed, warm = bursts.run(worker, self.queries[PRIMARY])
        result["priming_ns"] = elapsed
        result["priming"] = [self.answers.check(PRIMARY, x) for x in warm]
        result["warm"] = condition(store, False, self.args.smoke)
        result["primed"] = process(worker, self.args.smoke)
        elapsed, responses = bursts.run(worker, self.queries[PRIMARY])
        result.update(makespan_ns=elapsed)
        for slot, (request, response) in enumerate(zip(requests(launch), responses, strict=True)):
            sample = self.answers.check(PRIMARY, response)
            emit(self.stream, dict(index=index, event="request", slot=slot, **request, **sample))


if __name__ == "__main__":
    generate(options())
