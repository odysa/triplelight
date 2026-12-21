"""Single-store local subjects. Pinned commands, no downloads, and fresh loopback servers."""

from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import re
import socket
import subprocess
import time

from local_meter import build, clean_env, measured, reap
from protocol import RELEASES, digest, policy, require
from engines.measure import container, ready, wait_ready
from storage import store_files


QLEVER = "adfreiburg/qlever@sha256:d7ecda47b4d0132c190b4a73279761fd1c614f24cba4e894ca1ba8117cef6727"
CONFIG = "sha256:e5555bafa0d0ba40260309fd7773948408ec68aea6fff8133cb169b98b0136ec arm64 linux"
JARS = "e3c270a054d9db64094fb480fca9764696cffae518fea8718ce1ad03ee7f3213"
JAVA = ["java", "-Xmx1536m", "-XX:ActiveProcessorCount=1"]
LIMITS = ["--cpus=1", "--memory=1536m", "--memory-swap=1536m", "--user", "0:0"]
TIMEOUT = 8


def output(*cmd):
    return subprocess.check_output(cmd, text=True, timeout=15, stderr=subprocess.DEVNULL).strip()


def executable(directory, revision):
    binary = directory / "triplelight"
    checksums = {name: checksum for checksum, name in map(str.split, (directory / "checksums").read_text().splitlines())}
    require((directory / "revision").read_text().strip() == revision and
            digest(binary) == checksums["triplelight"], "wrong native executable")
    return binary


def tools(args):
    result = {}
    for name, revision in RELEASES.items():
        result[name] = dict(revision=revision, sha256=digest(executable(getattr(args, name), revision)))
    cp = args.classpath.read_text().strip().split(os.pathsep)
    jars = sha256(b"".join(bytes.fromhex(digest(Path(p))) for p in cp)).hexdigest()
    require(jars == JARS, "classpath does not match the pinned local Fuseki set")
    version = subprocess.check_output(["java", "-version"], stderr=subprocess.STDOUT, text=True).splitlines()[0]
    result["fuseki"] = dict(jars=jars, java=version)
    endpoint = output("docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    require(endpoint.startswith("unix:///") and os.environ.get("DOCKER_HOST", endpoint) == endpoint,
            "local Docker socket required")
    inspected = output("docker", "image", "inspect", QLEVER, "--format", "{{.Id}} {{.Architecture}} {{.Os}}")
    require(inspected == CONFIG, "wrong QLever image")
    result["qlever"] = dict(image=QLEVER, config=inspected)
    return result


def jena(args, work):
    return [*JAVA, f"-Djava.io.tmpdir={work / 'tmp'}", "-cp", args.classpath.read_text().strip()]


def mount(work):
    return [*LIMITS, "-v", f"{work / 'db'}:/index", "-v", f"{work / 'tmp'}:/tmp"]


def qlever_load(graph, db, log, stats, guard):
    db.mkdir()
    root = db.parent
    idfile = root / "index.cid"
    script = ('/qlever/qlever-index -i /index/graph -f /input.nt -F nt -p true -m 512MB; '
              'code=$?; cat /sys/fs/cgroup/memory.peak >/tmp/peak; exit "$code"')
    command = ["docker", "run", "--rm", "--pull=never", "--network=none", "--cidfile", idfile,
               *mount(root), "-v", f"{graph}:/input.nt:ro", "--entrypoint", "/bin/sh", QLEVER, "-c", script]
    try:
        build(command, root, clean_env(root, {}), log, stats, guard)
    except BaseException:
        cid = idfile.read_text().strip() if idfile.exists() else ""
        if re.fullmatch("[0-9a-f]{64}", cid):
            subprocess.run(["docker", "stop", cid], timeout=30, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
        raise
    stats["cgroup_peak"] = int((root / "tmp/peak").read_text())
    (root / "tmp/peak").unlink()


def load(args, subject, graph, root, logs, metrics, guard):
    db = root / "db"
    stats = metrics["load"] = {}
    log = logs / "build.log"
    if subject in RELEASES:
        command = [executable(getattr(args, subject), RELEASES[subject]), "build-disk", graph, db,
                   "--build-external", "--parallel-load=1", "--build-memory-mb=256"]
        flags = policy()["build"] if subject == "candidate" else {}
        build(command, root, clean_env(root, flags), log, stats, guard)
        metrics["snapshot"] = store_files(db, 4)
    elif subject == "qlever":
        qlever_load(graph, db, log, stats, guard)
    elif subject == "fuseki":
        env = clean_env(root, {})
        command = [*jena(args, root), "tdb2.tdbloader", "--loc", db, "--loader=sequential", graph]
        build(command, root, env, log, stats, guard)
        stats = metrics["statistics"] = {}
        temporary = root / "tmp/jena.opt"
        with temporary.open("xb") as target:
            build([*jena(args, root), "tdb2.tdbstats", "--loc", db], root, env,
                  logs / "stats.log", stats, guard, output=target)
            require(target.tell() > 0, "missing Jena statistics")
        temporary.replace(db / "Data-0001/stats.opt")
    else:
        raise ValueError("unregistered subject")


def loopback(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


@contextmanager
def serve(args, subject, arm, work, logs, stats):
    start = time.perf_counter_ns()
    if subject == "qlever":
        command = [*mount(work), "--stop-timeout", "3", "--entrypoint", "/qlever/qlever-server",
                   QLEVER, "-i", "/index/graph", "-p", "7001", "-m", "512MB", "-s", f"{TIMEOUT}s", "-n", "true"]
        with container(["docker"], 7001, command) as (cid, url):
            target = url + "/"
            wait_ready(lambda: ready(target, True), 60)
            stats["startup_ns"] = time.perf_counter_ns() - start
            try:
                yield target
            finally:
                stats["cgroup_peak"] = int(output("docker", "exec", cid, "cat", "/sys/fs/cgroup/memory.peak"))
                stats["elapsed_ns"] = time.perf_counter_ns() - start
        return
    db = work / "db"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    if subject == "fuseki":
        command = [*jena(args, work), "org.apache.jena.fuseki.main.cmds.FusekiMainCmd", "--localhost",
                   "--tdb2", f"--loc={db}", f"--port={port}", f"--timeout={TIMEOUT * 1000}", "/ds"]
        endpoint, flags = "/ds/sparql", {}
    else:
        command = [executable(getattr(args, subject), RELEASES[subject]), "serve", db, str(port), "--disk",
                   "--cache-mb=128", "--query-memory-mb=128", f"--query-timeout={TIMEOUT}", "--no-stats"]
        endpoint = "/sparql"
        flags = policy()["query"][arm] if subject == "candidate" else {}
        flags.update(TRIPLELIGHT_HOST="127.0.0.1", TRIPLELIGHT_SCRATCH_DIR=str(work / "tmp"))
    start = time.perf_counter_ns()
    with measured(command, work, clean_env(work, flags), logs / f"server-{arm}.log", stats) as proc:
        while not loopback(port):
            require(not reap(proc, stats, False), "server exited at startup")
            require(time.perf_counter_ns() - start < 60 * 10**9, "server startup deadline")
            time.sleep(.02)
        stats["startup_ns"] = time.perf_counter_ns() - start
        yield f"http://127.0.0.1:{port}{endpoint}"
