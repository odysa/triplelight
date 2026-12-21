#!/usr/bin/env python3
"""Measure the checked-in generated-graph query suites on one local Linux server at a time."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request

BENCH = Path(__file__).resolve().parents[2]
BOOT = Path("/proc/sys/kernel/random/boot_id")
sys.path.insert(0, str(BENCH / "vldb"))
import run_queries

DEFAULT_SUITES = ("lubm100", "watdiv-sf100")
SUITES = {"lubm100": "lubm", "watdiv-sf100": "watdiv",
          "bsbm-pc28500": "bsbm", "bsbm100m": "bsbm100q"}
ENGINES = ("qlever", "oxigraph", "fuseki", "virtuoso")
QLEVER = "adfreiburg/qlever@sha256:6482604498b7b084e7a831745ebbe5b688850ef236f8eb608708d7920018f8ce"
VIRTUOSO = "openlink/virtuoso-opensource-7@sha256:0dbe1ab4fa0cb7bbafc1f6c0c2b0a5d6f22d918dbd17672f2ddb24580aa6756a"
PRESSURE = ["-c", "1MB", "-e", "1MB", "-E", "1MB", "-k", "0"]
VIRT_SETTINGS = [
    "Parameters_NumberOfBuffers=1000000", "Parameters_MaxDirtyBuffers=750000",
    "Parameters_MaxQueryMem=4G", "Parameters_ThreadsPerQuery=4",
    "Parameters_DirsAllowed=.,/import,/usr/share/proj", "SPARQL_ResultSetMaxRows=2000000",
    "SPARQL_MaxQueryCostEstimationTime=0", "SPARQL_MaxQueryExecutionTime=300",
]


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def store_mb(path):
    # Apparent size after loading. Some container-created files are private.
    try:
        size = subprocess.check_output(["du", "-sb", path], stderr=subprocess.DEVNULL)
        return round(int(size.split()[0]) / (1024 * 1024), 2)
    except (OSError, subprocess.CalledProcessError):
        return None


def load(cmd, work, stdout=None, env=None):
    start = time.monotonic()
    with (work / "load.log").open("ab") as log:
        subprocess.run(cmd, check=True, cwd=work, env=env, timeout=3600, stdout=stdout or log, stderr=log)
    return round(time.monotonic() - start, 3)


def wait_ready(probe, timeout, proc=None):
    end = time.monotonic() + timeout
    error = "no response"
    while time.monotonic() < end:
        if proc and proc.poll() is not None:
            raise RuntimeError("server exited during startup, see server.log")
        try:
            if probe():
                return
        except (OSError, ValueError, subprocess.SubprocessError, RuntimeError) as exc:
            error = str(exc)
        time.sleep(.5)
    raise RuntimeError(f"server readiness failed: {error}")


def ready(url, clear):
    if clear:
        request = url + "?cmd=cache-stats"
    else:
        request = urllib.request.Request(url, urllib.parse.urlencode({"query": "ASK { ?s ?p ?o }"}).encode(),
                                         {"Accept": "application/sparql-results+json"})
    with urllib.request.urlopen(request, timeout=5) as response:
        data = json.load(response)
    return "num-results-unpinned" in data if clear else data.get("boolean") is True


def drain(out, label, url, info, clear=False, proc=None):
    replay = info.get("replay", False)
    wait_ready(lambda: ready(url, clear or replay), 90 if label.startswith("fuseki") else 60, proc)
    dataset = info["dataset"]
    queries = run_queries.load_queries(str(BENCH / SUITES[dataset]))
    if not queries:
        raise RuntimeError(f"empty query suite for {dataset}")
    name = f"{label}-{dataset}.json"
    meta = dict(info, clear_before_each_request=clear,
                queries_sha256={k: hashlib.sha256(q.encode()).hexdigest() for k, q in queries})
    (out / ("info-" + name)).write_text(json.dumps(meta, indent=2) + "\n")
    report = {}
    for key, query in queries:
        try:
            row = run_queries.measure(url, query, 5, clear=clear, ordered="ORDER BY" in query.upper())
            if replay:
                with urllib.request.urlopen(url + "?cmd=cache-stats", timeout=30) as response:
                    row["cache_after_group"] = json.load(response)
            print(label, dataset, key, row["rows_sha256"][0], round(row["median_ms"], 3), flush=True)
        except Exception as exc:
            row = {"error": str(exc)[:180]}
            print(label, dataset, key, row, file=sys.stderr, flush=True)
        report[key] = row
        (out / name).write_text(json.dumps(report, indent=2) + "\n")
        if (clear or replay) and "error" in row:
            raise RuntimeError(f"QLever drain failed for {key}: {row['error']}")
    return all("error" not in row for row in report.values())


@contextmanager
def container(docker, port, args, env=None):
    # The daemon chooses the host port and container ID. Stop only this instance.
    cmd = [*docker, "run", "--rm", "--pull=never", "-d", "-p", f"127.0.0.1::{port}", *args]
    cid = subprocess.check_output(cmd, text=True, env=env).strip()
    if not re.fullmatch("[0-9a-f]{64}", cid):
        raise RuntimeError("expected a new container ID")
    try:
        address = subprocess.check_output([*docker, "port", cid, f"{port}/tcp"], text=True).strip()
        if not re.fullmatch(r"127\.0\.0\.1:\d+", address):
            raise RuntimeError(f"unexpected Docker port binding {address}")
        yield cid, "http://" + address
    finally:
        subprocess.run([*docker, "stop", cid], check=True, timeout=60, stdout=subprocess.DEVNULL)


def qlever(docker, nt, work, info, profile, *, collect=None, limits=()):
    index = work / "index"
    index.mkdir()
    common = [*limits, "--user", "0:0", "-v", f"{index}:/index"]
    prefix = ["-i", f"/index/{nt.stem}"]
    cidfile = work / "index.cid"
    cmd = [*docker, "run", "--rm", "--pull=never", "--network=none", "--cidfile", cidfile, *common,
           "-v", f"{nt}:/data/{nt.name}:ro", "--entrypoint", "/qlever/qlever-index",
           QLEVER, *prefix, "-f", f"/data/{nt.name}", "-F", "nt", "-p", "true", "-m", "12G"]
    try:
        info.update(image=QLEVER, load_s=load(cmd, work))
    except BaseException:
        # Killing a timed-out Docker client can leave the indexer running.
        cid = cidfile.read_text().strip() if cidfile.exists() else ""
        if re.fullmatch("[0-9a-f]{64}", cid):
            subprocess.run([*docker, "stop", cid], timeout=60)
        raise
    info["store_mb"] = store_mb(index)
    profiles = {"both": ["pressure", "default"], "all": ["pressure", "default", "replay"]}
    for mode in profiles.get(profile, [profile]):
        flags = PRESSURE if mode == "pressure" else []
        args = [*common, "--entrypoint", "/qlever/qlever-server", QLEVER, *prefix,
                "-p", "7001", "-m", "12G", "-s", "150s", "-n", "true", *flags]
        with container(docker, 7001, args) as (cid, url):
            if collect is not None:
                collect(url + "/", cid=cid, clear=mode != "replay")
                continue
            label = "qlever" if flags else f"qlever-{mode}"
            drain(work.parent, label, url + "/", dict(info, cache_args=flags, replay=mode == "replay"),
                  clear=mode != "replay")


def virtuoso(docker, nt, work, info, *, collect=None, limits=()):
    db = work / "database"
    db.mkdir()
    graph = f"http://bench/{nt.stem}"
    settings = [arg for setting in VIRT_SETTINGS for arg in ("-e", "VIRT_" + setting)]
    args = [*limits, "-e", "DBA_PASSWORD", *settings, "-v", f"{db}:/database",
            "-v", f"{nt}:/import/{nt.name}:ro", VIRTUOSO]
    with container(docker, 8890, args, env=dict(os.environ, DBA_PASSWORD=secrets.token_hex(16))) as (cid, url):
        def sql(statement, timeout=3600):
            cmd = [*docker, "exec", cid, "sh", "-c", 'exec isql 1111 dba "$DBA_PASSWORD" "$1"',
                   "isql", "exec=" + statement]
            text = subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT, timeout=timeout)
            if "*** Error" in text:
                raise RuntimeError(text[-500:])
            return text

        wait_ready(lambda: sql("status();", 5), 120)
        start = time.monotonic()
        sql(f"ld_dir('/import', '{nt.name}', '{graph}');")
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(sql, ["rdf_loader_run();"] * 4))
        sql("checkpoint;")
        info.update(load_s=round(time.monotonic() - start, 3), store_mb=store_mb(db),
                    image=VIRTUOSO, settings=VIRT_SETTINGS)
        status = sql("SELECT 'TL_LOAD_OK' AS marker FROM DB.DBA.load_list WHERE ll_state=2 AND ll_error IS NULL;")
        if not re.search(r"(?m)^\s*TL_LOAD_OK\s*$", status):
            raise RuntimeError("Virtuoso bulk load did not complete")
        try:
            sql('GRANT SPARQL_SELECT TO "SPARQL";')
        except (RuntimeError, subprocess.CalledProcessError):
            # Some images already grant SELECT. The subsequent ASK must still succeed.
            info["grant_warning"] = "GRANT failed"
        params = urllib.parse.urlencode({"default-graph-uri": graph, "format": "application/sparql-results+json"})
        if collect is not None:
            return collect(url + "/sparql?" + params, cid=cid)
        return drain(work.parent, "virtuoso", url + "/sparql?" + params, info)


def native(engine, tools, nt, work, info, optimized, *, collect=None, leaf=None):
    db = work / "database"
    env = os.environ.copy()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    if engine == "oxigraph":
        exe = tools / "oxigraph"
        info.update(version=subprocess.check_output([exe, "--version"], text=True).strip(),
                    binary_sha256=digest(exe))
        if not re.search(r"\b0\.5\.14\b", info["version"]):
            raise RuntimeError(f"expected Oxigraph 0.5.14, got {info['version']}")
        info["load_s"] = load([exe, "load", "--location", db, "--file", nt], work)
        if optimized:
            info["optimization_s"] = load([exe, "optimize", "--location", db], work)
        serve = [exe, "serve-read-only", "--location", db, "--bind", f"127.0.0.1:{port}"]
        endpoint = "/query"
    else:
        jena, fuseki = tools / "apache-jena-6.4.0", tools / "apache-jena-fuseki-6.4.0"
        info.update(version="6.4.0", jena_core_sha256=digest(jena / "lib/jena-core-6.4.0.jar"),
                    fuseki_sha256=digest(fuseki / "fuseki-server.jar"))
        env.update(JENA_HOME=str(jena), FUSEKI_HOME=str(fuseki), FUSEKI_BASE=str(work / "run"))
        info["load_s"] = load([jena / "bin/tdb2.tdbloader", "--loc", db, nt], work, env=env)
        if optimized:
            tmp = work / "stats.tmp"
            with tmp.open("xb") as f:
                info["optimization_s"] = load([jena / "bin/tdb2.tdbstats", "--loc", db], work, f, env)
            if not tmp.stat().st_size:
                raise RuntimeError("empty optimizer statistics")
            tmp.rename(db / "Data-0001/stats.opt")
        env["JVM_ARGS"] = "-Xmx12g"
        serve = [fuseki / "fuseki-server", f"--loc={db}", "--localhost", f"--port={port}", "/ds"]
        endpoint = "/ds/sparql"
    label = engine + ("-optimized" if optimized else "")
    info["store_mb"] = store_mb(db)
    with (work / "server.log").open("wb") as log:
        if leaf:
            serve = leaf.command(serve)
        proc = subprocess.Popen(serve, cwd=work, env=env, stdout=log, stderr=log, start_new_session=True)
        try:
            url = f"http://127.0.0.1:{port}{endpoint}"
            if collect is not None:
                return collect(url, proc=proc)
            return drain(work.parent, label, url, info, proc=proc)
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("datasets", type=Path, help="directory of generated .nt files")
    parser.add_argument("output", type=Path, help="new scratch directory for indexes, logs and reports")
    parser.add_argument("--tools", type=Path, default=Path(os.getenv("TOOLS", "tools")))
    parser.add_argument("--engines", nargs="+", choices=ENGINES, default=ENGINES)
    parser.add_argument("--suites", nargs="+", choices=SUITES, default=list(DEFAULT_SUITES))
    parser.add_argument("--qlever-cache", choices=["pressure", "default", "both", "replay", "all"], default="pressure")
    parser.add_argument("--optimized", action="store_true", help="run Oxigraph optimize and generate TDB2 statistics")
    args = parser.parse_args()
    host = os.getenv("DOCKER_HOST", "unix:///var/run/docker.sock")
    if not host.startswith("unix:///") and set(args.engines) & {"qlever", "virtuoso"}:
        parser.error("a local Docker daemon is required")
    docker = ["docker", "--host", host]
    # run_queries uses urlopen for both the cache commands and SELECTs.
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect()))
    out = args.output.absolute()
    out.mkdir(mode=0o700)
    boot = BOOT.read_text().strip()
    success = True
    for engine in args.engines:
        for dataset in args.suites:
            nt = args.datasets.resolve() / (dataset + ".nt")
            work = out / f"{engine}-{dataset}"
            work.mkdir()
            info = dict(dataset=dataset, boot=boot, input_sha256=digest(nt))
            if engine == "qlever":
                qlever(docker, nt, work, info, args.qlever_cache)
            elif engine == "virtuoso":
                success &= virtuoso(docker, nt, work, info)
            else:
                success &= native(engine, args.tools.resolve(), nt, work, info, args.optimized)
    return 0 if success else 1


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    sys.exit(main())
