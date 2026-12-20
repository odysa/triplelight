#!/usr/bin/env python3
"""Fresh process comparisons. One suite warmup, one suite pass, six paired blocks or twelve layout pairs."""
import argparse
from contextlib import closing, contextmanager
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import platform
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import time
from urllib.parse import urlencode, urlsplit

from block_report import audit, load_reference, order, query_hashes, reference_option, validate_layouts
from cgroup_v2 import Budget, Leaf
from engines.measure import QLEVER, container, digest, ready, wait_ready
from run_queries import load_queries, server
from verify_select import Rejected, verify
from wdbench.framed import Oversized, read

MAX_BYTES = 4 << 30
LIMITS = dict(max_rows=16_000_000, max_bytes=MAX_BYTES, scratch_bytes=2 << 30)


def layout_files(args):
    from storage import store_files
    return {"four": store_files(args.store, 4), "six": store_files(args.peer_store, 6)}


def peer_store_hash(args):
    if args.peer == "six":
        return digest(args.peer_store / "MANIFEST")
    if args.peer == "fuseki":
        return digest(args.peer_store / "Data-0001" / "stats.opt")
    if args.peer == "qlever":
        return digest(Path(str(args.peer_store) + ".meta-data.json"))
    # A read-only RocksDB open may create new LOG files. Bind the version
    # selected by CURRENT and the persistent store identity instead.
    current = (args.peer_store / "CURRENT").read_text().strip()
    if not re.fullmatch("MANIFEST-[0-9]+", current):
        raise ValueError("bad RocksDB CURRENT")
    identity = digest(args.peer_store / "IDENTITY")
    version = digest(args.peer_store / current)
    return hashlib.sha256((identity + version).encode()).hexdigest()


def checked(source, ordered, verifier=None, *, qlever=False):
    if verifier is not None and not qlever:
        from fast_select import canonical
        return canonical(source, ordered, binary=verifier, **LIMITS)
    with (source.open("rb") if isinstance(source, Path) else io.BytesIO(source)) as stream:
        return verify(stream, ordered=ordered, qlever=qlever, **LIMITS)["typed"]


def clear_cache(url):
    # Use a separate, fresh connection for each command, outside timing.
    for cmd in ("clear-cache-complete", "cache-stats"):
        with closing(http.client.HTTPConnection(url.hostname, url.port, timeout=30)) as conn:
            conn.request("GET", url.path + "?cmd=" + cmd)
            with conn.getresponse() as reply:
                if reply.status != 200:
                    raise RuntimeError("cache control failed")
                body = reply.read()
    state = json.loads(body)
    if "num-results-unpinned" not in state or any(state.values()):
        raise RuntimeError("result cache not empty")
    return state


def http_passes(endpoint, queries, verifier, results, *, qlever=False):
    target = urlsplit(endpoint)
    if target.scheme != "http" or target.hostname != "127.0.0.1" or not target.port:
        raise ValueError("local HTTP endpoint required")
    for sample in range(2):
        for name, text in queries:
            args = urlencode({"query": text}).encode()
            headers = {"Accept": "application/sparql-results+json",
                       "Content-Type": "application/x-www-form-urlencoded"}
            state = clear_cache(target) if qlever else None
            with closing(http.client.HTTPConnection(target.hostname, target.port, timeout=180)) as conn:
                start = time.perf_counter_ns()
                conn.request("POST", target.path, args, headers)
                with conn.getresponse() as reply:
                    if reply.status != 200:
                        raise RuntimeError(f"HTTP status {reply.status} for {name}")
                    body = read(reply, MAX_BYTES)
                    ns = time.perf_counter_ns() - start
                    if reply.headers.get_content_type() not in {"application/sparql-results+json", "application/json"}:
                        raise ValueError("expected JSON SELECT result")
            result = checked(body, "ORDER BY" in text.upper(), verifier, qlever=qlever)
            results.append(dict(name=name, sample=sample, ns=ns, answer=result, bytes=len(body),
                                wire_sha256=hashlib.sha256(body).hexdigest(), cache_after_clear=state))
            del body


def materialize(binary, store, mode, queries, leaf, verifier, work, results, cache):
    out = work / "exports"
    cmd = [binary, store, mode, "passes", out]
    for i, (_, text) in enumerate(queries):
        f = work / f"{i}.rq"
        f.write_text(text)
        cmd.append(f)
    lines = subprocess.check_output(leaf.command(cmd) if leaf else cmd, text=True, timeout=3600,
                                    env=dict(os.environ, BENCH_CACHE_MIB=str(cache)))
    rows = [tuple(map(int, line.split())) for line in lines.splitlines()]
    expected = [(i, j) for j in range(2) for i in range(len(queries))]
    if [row[:2] for row in rows] != expected:
        raise ValueError("embedded sweep order or coverage changed")
    for i, sample, count, ns, drop_ns in rows:
        name, text = queries[i]
        path = out / f"{i}-{sample}.json"
        result = checked(path, "ORDER BY" in text.upper(), verifier)
        if result[0] != count or ns <= 0 or drop_ns < 0:
            raise ValueError("bad embedded row count or sample")
        results.append(dict(name=name, sample=sample, ns=ns, drop_ns=drop_ns, answer=result,
                            bytes=path.stat().st_size, wire_sha256=digest(path)))
        path.unlink()


@contextmanager
def native_peer(arm, binary, db, leaf, work):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        addr = f"127.0.0.1:{sock.getsockname()[1]}"
    env = os.environ.copy()
    if arm == "fuseki":
        directory = binary.resolve().parent
        env.update(FUSEKI_HOME=str(directory), FUSEKI_BASE=str(work / "run"), JVM_ARGS="-Xmx12g")
        cmd = [binary.resolve(), f"--loc={db.resolve()}", "--localhost", f"--port={addr.split(':')[1]}", "/ds"]
        url = f"http://{addr}/ds/sparql"
    else:
        cmd = [binary.resolve(), "serve-read-only", "--location", db.resolve(), "--bind", addr]
        url = f"http://{addr}/query"
    with tempfile.TemporaryFile() as log:
        proc = subprocess.Popen(leaf.command(cmd) if leaf else cmd, stdout=log, stderr=log,
                                start_new_session=True, cwd=work, env=env)
        try:
            wait_ready(lambda: ready(url, False), 120, proc)
            if leaf:
                leaf.snapshot(proc)
            yield url
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()


def qlever(args, queries, record, budget):
    # Only use the local daemon, a pinned image already present on the host
    # and a private loopback port. Docker owns and cleans up its cgroup.
    docker = ["docker", "--host", "unix:///var/run/docker.sock"]
    index = args.peer_store.resolve()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", index.name) or not Path(str(index) + ".meta-data.json").is_file():
        raise ValueError("expected a QLever index basename")
    if ":" in str(index.parent):
        raise ValueError("invalid mount directory")
    flags = ["--user", "0:0", "-v", f"{index.parent}:/index:ro"]
    if budget:
        mem = str(budget.controls["memory.max"])
        flags += ["--memory", mem, "--memory-swap", mem, "--cpuset-cpus",
                  ",".join(map(str, sorted(os.sched_getaffinity(0))))]
    cmd = [*flags, "--entrypoint", "/qlever/qlever-server", QLEVER,
           "-i", f"/index/{index.name}", "-p", "7001", "-m", "12G", "-s", "150s", "-n", "true",
           "--no-metrics-log"]
    with container(docker, 7001, cmd) as (cid, url):
        url += "/"
        wait_ready(lambda: ready(url, True), 120)
        wait_ready(lambda: ready(url, False), 120)
        if budget:
            pid = int(subprocess.check_output([*docker, "inspect", "--format={{.State.Pid}}", cid]))
            entry = Path(f"/proc/{pid}/cgroup").read_text().strip()
            if not entry.startswith("0::/") or cid not in entry:
                raise RuntimeError("container cgroup unavailable")
            parent = Path("/sys/fs/cgroup") / entry[4:]
            monitor = Leaf(parent, {k: budget.controls[k] for k in ("memory.max", "memory.swap.max")})
            record["ready"] = monitor.snapshot()
            record["controls"] = monitor.controls
            record["cpus"] = sorted(os.sched_getaffinity(pid))
        http_passes(url, queries, args.verifier, record["samples"], qlever=True)
        if budget:
            record["resources"] = monitor.snapshot()


def run_arm(args, arm, queries, record, budget):
    if arm == "qlever":
        return qlever(args, queries, record, budget)
    binary = args.binary if arm == "triplelight" else args.peer_binary
    store = args.store if arm == "triplelight" else args.peer_store
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        if args.mode != "http" and arm == "triplelight":
            # Opening a writable embedded database creates a WAL and
            # statistics. Start from a byte copy every time.
            root = work / "db"
            shutil.copytree(store, root / "base-0")
            (root / "CURRENT").write_text("base-0\n")
            store = root
        leaf = budget.create() if budget else None
        try:
            if leaf:
                record["controls"] = leaf.controls
                record["cpus"] = sorted(os.sched_getaffinity(0))
            if args.mode != "http":
                return materialize(binary, store, args.mode, queries, leaf, args.verifier,
                                   work, record["samples"], args.cache_mib)
            if arm in ("triplelight", "six"):
                with server(binary, store, True, cache_mib=args.cache_mib, leaf=leaf) as (url, _):
                    wait_ready(lambda: ready(url, False), 120)
                    if leaf:
                        record["ready"] = leaf.snapshot()
                    return http_passes(url, queries, args.verifier, record["samples"])
            with native_peer(arm, binary, store, leaf, work) as url:
                if leaf:
                    record["ready"] = leaf.snapshot()
                return http_passes(url, queries, args.verifier, record["samples"])
        finally:
            if leaf:
                record["resources"] = leaf.close()


def collect(args):
    queries = load_queries(args.suite)
    hashes = query_hashes(queries)
    args.cache_mib = args.memory_mib // 2 if args.parent else 6144
    base = args.store / "MANIFEST"
    if (args.store / "CURRENT").exists():
        raise ValueError("use a bare immutable TripleLight store")
    boot = Path("/proc/sys/kernel/random/boot_id")
    budget = Budget(args.parent, args.memory_mib) if args.parent else None
    schedule = order(args.peer)
    manifest = digest(base)
    reference = load_reference(args.reference, hashes, manifest)
    meta = dict(format="paired-suites-v1", mode=args.mode, peer=args.peer, order=schedule, suite=list(hashes),
                timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                kernel=platform.release(), boot=boot.read_text().strip() if boot.exists() else None,
                cpu_affinity=sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
                rayon_threads=os.getenv("RAYON_NUM_THREADS"), cache_mib=args.cache_mib, stats=True,
                budget=budget.controls if budget else None, query_sha256=hashes, manifest_sha256=manifest, reference=reference,
                binaries={"triplelight": digest(args.binary)}, verifier=digest(args.verifier) if args.verifier else None)
    if args.peer:
        meta["peer_store_sha256"] = peer_store_hash(args)
        meta["binaries"][args.peer] = QLEVER if args.peer == "qlever" else digest(args.peer_binary)
        if args.peer == "fuseki":
            meta["fuseki_sha256"] = digest(args.peer_binary.resolve().with_name("fuseki-server.jar"))
    if args.peer == "six":
        meta["layouts"] = layout_files(args)
        validate_layouts(meta)
    args.output.mkdir()
    (args.output / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n")
    with (args.output / "starts.jsonl").open("x") as log:
        for i, block in enumerate(schedule):
            for arm in block:
                row = dict(block=i, arm=arm, samples=[])
                try:
                    run_arm(args, arm, queries, row, budget)
                    if digest(base) != meta["manifest_sha256"]:
                        raise RuntimeError("store manifest changed")
                    if args.peer and peer_store_hash(args) != meta["peer_store_sha256"]:
                        raise RuntimeError("peer store changed")
                    if any(row.get("resources", {}).get(k, 0) for k in ("oom", "oom_kill")):
                        raise RuntimeError("worker killed")
                    row["outcome"] = "complete"
                except (OSError, ValueError, RuntimeError, EOFError, Oversized, Rejected,
                        subprocess.SubprocessError, http.client.HTTPException) as e:
                    row["outcome"] = type(e).__name__
                    print(f"block {i} {arm} failed: {e}", file=os.sys.stderr)
                log.write(json.dumps(row, separators=(",", ":")) + "\n")
                log.flush()
                print(i, arm, row["outcome"], flush=True)
    if args.peer == "six":
        if (layout_files(args) != meta["layouts"] or digest(args.binary) != meta["binaries"]["six"]
                or boot.exists() and boot.read_text().strip() != meta["boot"]):
            raise RuntimeError("layout comparison files or host changed")
        meta["rechecked"] = True
        (args.output / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n")
    report = audit(args.output, args.suite, args.reference)
    (args.output / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return int(not report["complete"])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("suite", help="directory of SELECT queries")
    p.add_argument("store", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--mode", choices=("http", "owned", "ids"), required=True)
    p.add_argument("--binary", type=Path, required=True)
    p.add_argument("--peer", choices=("oxigraph", "qlever", "fuseki", "six"))
    p.add_argument("--peer-binary", type=Path)
    p.add_argument("--peer-store", type=Path)
    p.add_argument("--parent", type=Path, help="empty delegated cgroup parent")
    p.add_argument("--memory-mib", type=int, default=24576)
    p.add_argument("--verifier", type=Path, help="optional streaming verifier executable")
    reference_option(p)
    args = p.parse_args(argv)
    if bool(args.peer) != bool(args.peer_store) or (args.peer in ("oxigraph", "fuseki")) != bool(args.peer_binary):
        p.error("supply the peer store and a binary for Oxigraph or Fuseki")
    if args.mode == "ids" and args.peer or args.mode != "http" and args.peer in ("qlever", "fuseki", "six"):
        p.error("compare HTTP to HTTP or fully materialized Rust to Rust")
    if args.memory_mib < 2 or args.memory_mib % 2 or (not args.parent and args.memory_mib != 24576):
        p.error("supply a delegated parent and a positive even memory cap")
    if args.peer == "six":
        args.peer_binary = args.binary
    return collect(args)


if __name__ == "__main__":
    raise SystemExit(main())
