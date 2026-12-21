#!/usr/bin/env python3
"""Run the registered training fixtures on one dedicated Linux host, one server at a time."""
import argparse
from collections import Counter
from contextlib import contextmanager
import os
from pathlib import Path
import platform
import shutil
import signal
import stat
import subprocess
import time
import traceback
from urllib.parse import urlsplit
import urllib.request

from peers import (CPU_COUNT, MEMORY_MIB, NATIVE, QLEVER, VIRTUOSO, SCRATCH_BYTES, digest, encoded, fixed,
                   inputs, line, parse, policy, require, revision, sha, slots)
from peers_http import Capture, questions
from engines import measure
from cgroup_v2 import Budget, Leaf, fields
from run_queries import server
from peers_store import capture as store_identity

DOCKER = ["docker", "--host", "unix:///var/run/docker.sock"]
CONTAINERS = {"qlever", "virtuoso"}


def release_files(args):
    raw = args.releases.read_bytes()
    require(digest(raw) == args.releases_sha256 and revision(args.driver), "release manifest or driver")
    names = parse(raw)
    require(names.keys() == {"base", "candidate"}, "release names")
    for arm, meta in names.items():
        require(meta.keys() == {"label", "revision", "archive_sha256", "binary_sha256"}
                and revision(meta["revision"]) and sha(meta["archive_sha256"]), "release identity")
        require(meta["label"] in ({"fresh1", "sysref1"} if arm == "base" else {"sys1"}), "wrong release")
        require(measure.digest(getattr(args, arm)) == meta["binary_sha256"], "worker digest changed")
    for filename, expected in NATIVE.items():
        require(measure.digest(args.tools / filename) == expected, "native peer digest changed")
    for image in (QLEVER, VIRTUOSO):
        subprocess.run([*DOCKER, "image", "inspect", image], check=True, stdout=subprocess.DEVNULL, timeout=30)
    return names


def preflight(args):
    require(platform.system() == "Linux" and len(os.sched_getaffinity(0)) == CPU_COUNT
            and os.environ.get("RAYON_NUM_THREADS") == str(CPU_COUNT), "Linux and four CPUs required")
    require(not any(k.startswith(("TL_", "TRIPLELIGHT_")) for k in os.environ), "inherited controls")
    switches = policy(args.policy.read_bytes(), args.policy_sha256)
    return dict(releases=release_files(args), driver=args.driver, policy=switches,
                policy_sha256=args.policy_sha256, kernel=platform.release(), arch=platform.machine(),
                boot_sha256=digest(measure.BOOT.read_bytes()), cpus=sorted(os.sched_getaffinity(0)))


def container_leaf(cid, budget):
    pid = int(subprocess.check_output([*DOCKER, "inspect", "--format={{.State.Pid}}", cid], timeout=10))
    entry = Path(f"/proc/{pid}/cgroup").read_text().strip()
    require(entry.startswith("0::/") and cid in entry and ".." not in Path(entry[4:]).parts, "container cgroup")
    require(os.sched_getaffinity(pid) == os.sched_getaffinity(0), "container CPUs")
    return Leaf(Path("/sys/fs/cgroup") / entry[4:], {k: budget.controls[k] for k in ("memory.max", "memory.swap.max")})


def snapshot(leaf, proc=None):
    return dict(leaf.snapshot(proc), cpu_usec=fields(leaf.path / "cpu.stat")["usage_usec"])


def available(path):
    fs = os.statvfs(path)
    return fs.f_bavail * fs.f_frsize


def allocation(root):
    """File totals after loading. Some container database files may be inaccessible."""
    def walk(folder):
        for path in folder.iterdir():
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode):
                yield from walk(path)
            elif stat.S_ISREG(info.st_mode):
                yield info

    try:
        files = {(info.st_dev, info.st_ino): info for info in walk(root)}
        return dict(logical=sum(s.st_size for s in files.values()), physical=sum(s.st_blocks * 512 for s in files.values()),
                    files=len(files))
    except OSError:
        return None


@contextmanager
def options(settings, scratch):
    # The serial runner rejects every inherited engine flag at preflight.
    flags = dict(settings, TRIPLELIGHT_HOST="127.0.0.1", TRIPLELIGHT_SCRATCH_DIR=str(scratch))
    os.environ.update(flags)
    try:
        yield
    finally:
        for key in flags:
            del os.environ[key]


def start(arm, args, record, work, nt, leaf, collect, plan):
    """Existing peer loaders choose their established layout, cache and statistics settings."""
    db = work / "database"
    info = record["build"]
    if arm in CONTAINERS:
        limit = str(MEMORY_MIB << 20)
        flags = ["--memory", limit, "--memory-swap", limit, "--cpuset-cpus", ",".join(map(str, plan["cpus"]))]
        if arm == "qlever":
            measure.qlever(DOCKER, nt, work, info, "default", limits=flags, collect=collect)
        else:
            measure.virtuoso(DOCKER, nt, work, info, limits=flags, collect=collect)
    elif arm in {"oxigraph", "fuseki"}:
        measure.native(arm, args.tools, nt, work, info, optimized=True, leaf=leaf, collect=collect)
    else:
        exe = getattr(args, arm)
        opts = plan["policy"] if arm == "candidate" else {"build": {}, "query": {}}
        env = dict(os.environ, TMPDIR=str(work), **opts["build"])
        info["load_s"] = measure.load([exe, "build-disk", nt, db, "--build-external"], work, env=env)
        info["files"] = store_identity(db, args.output / "stores")
        with options(opts["query"], work), server(
                exe, db, False, cache_mib=plan["triplelight"]["cache_mib"], leaf=leaf) as (url, _):
            collect(url)


def launch(args, plan, budget, index, capture, stream, skip):
    family, arm = plan["schedule"][index]
    record = dict(index=index, arm=arm, family=family, started_ns=time.time_ns(), build={})
    queue = list(slots(plan, index))
    outcome = Counter()

    def emit(row):
        iteration, spec = queue.pop(0)
        sample = dict(index=index, iteration=iteration, id=spec["id"], **row)
        stream.write(line(sample))
        stream.flush()
        outcome[row["status"]] += 1

    work = args.scratch / f"start-{index}"
    folder = args.scratch / "inputs" / family
    leaf = None

    def collect(url, *, cid=None, proc=None, clear=False):
        require(clear == (arm == "qlever") and (cid is not None) == (arm in CONTAINERS), "worker transport")
        target = urlsplit(url)
        if arm not in {"base", "candidate", "virtuoso"}:
            measure.wait_ready(lambda: measure.ready(url, clear), 90, proc)
        monitor = container_leaf(cid, budget) if cid else leaf
        record["controls"] = monitor.controls
        record["ready"] = snapshot(monitor, proc)
        record["store"] = allocation(work / ("index" if arm == "qlever" else "database"))
        payloads = {q["id"]: payload for q, payload in questions(folder, plan["graphs"][family])}
        window = None
        while queue:
            iteration, spec = queue[0]
            if "warmed" not in record and iteration == 1:
                record["warmed"] = snapshot(monitor)
                window = time.perf_counter_ns()
            result = capture.ask(target, clear, spec, payloads[spec["id"]])
            emit(result)
            if result["status"] in {"timeout", "oversized", "transport_error", "cache_error"}:
                record["cause"] = result["status"]
                break
        if window is not None:
            record["window_ns"] = time.perf_counter_ns() - window
        record["end"] = snapshot(monitor)

    try:
        if skip:
            record["cause"] = skip
        else:
            work.mkdir()
            if arm not in CONTAINERS:
                leaf = budget.create()
            start(arm, args, record, work, folder / "graph.nt", leaf, collect, plan)
            require("cause" in record or not queue, "collector did not complete")
    except Exception as exc:
        record["cause"] = "engine_error"
        record["error"] = type(exc).__name__
        (args.output / "errors" / f"start-{index}.log").write_text(traceback.format_exc())
    finally:
        if leaf is not None:
            record["final"] = leaf.close()
    if "cause" in record:
        for name in ("server.log", "load.log"):
            log = work / name
            if log.is_file():
                shutil.copyfile(log, args.output / "errors" / f"start-{index}-{name}")
    while queue:
        emit(dict(status="unattempted", cause=record["cause"]))
    return dict(record, outcomes=outcome, ended_ns=time.time_ns())


def run(args):
    pin = preflight(args)
    budget = Budget(args.parent, MEMORY_MIB)
    args.output.mkdir()
    (args.output / "stores").mkdir()
    args.scratch.mkdir()
    require(args.output.stat().st_dev == args.scratch.stat().st_dev, "workspace device")
    inputs_root = args.scratch / "inputs"
    inputs_root.mkdir()
    plan = dict(fixed(inputs(inputs_root)), **pin, started_ns=time.time_ns())
    for family in plan["graphs"]:
        # The container's unprivileged process also reads this generated file.
        (inputs_root / family / "graph.nt").chmod(0o444)
    (args.output / "plan.json").write_bytes(encoded(plan))
    capture = Capture(args.output)
    start_ns = time.perf_counter_ns()
    free = available(args.scratch)
    skip = None
    with (args.output / "samples.jsonl").open("xb") as samples, (args.output / "starts.jsonl").open("xb") as starts:
        for index, item in enumerate(plan["schedule"]):
            if free - available(args.scratch) >= 3 * SCRATCH_BYTES // 4:
                skip = "disk_guard"
            if time.perf_counter_ns() - start_ns > 1380 * 1_000_000_000:
                skip = "time_guard"
            print(index, *item, "starting", time.strftime("%FT%TZ", time.gmtime()), flush=True)
            record = launch(args, plan, budget, index, capture, samples, skip)
            record["free_bytes"] = available(args.scratch)
            starts.write(line(record))
            starts.flush()
            print(index, record["outcomes"], record["free_bytes"], flush=True)
    end_ns = time.time_ns()
    require(pin == preflight(args), "changed release or machine")
    files = {str(p.relative_to(args.output)): digest(p.read_bytes())
             for p in sorted(args.output.rglob("*")) if p.is_file()}
    (args.output / "complete.json").write_bytes(encoded(dict(files=files, ended_ns=end_ns, free_bytes=free)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("base", "candidate", "tools", "parent", "policy", "releases", "output", "scratch"):
        parser.add_argument("--" + option, type=lambda text: Path(text).absolute(), required=True)
    for option in ("driver", "policy-sha256", "releases-sha256"):
        parser.add_argument("--" + option, required=True)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({}), measure.NoRedirect()))
    run(parser.parse_args())


if __name__ == "__main__":
    main()
