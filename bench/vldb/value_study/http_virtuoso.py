"""Native Virtuoso 7.2.17. Build privately, then expose only loopback SPARQL."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from pathlib import Path
import re
import resource
import secrets
import shutil
import socket
import string
import subprocess
import sys
import time
from typing import NamedTuple
from urllib.parse import urlencode

from inputs import sha
from process import run, usage

VERSION = "7.2.17"
PROFILE = dict(loader="ld_dir", server="http-only", permissions="SPARQL_SELECT",
               buffers=1_000_000, dirty=750_000, query_memory="4G", rows=2_000_000,
               graph="http://bench/{suite}",
               # The native server negotiates /sparql as HTML before reading format=.
               accept="application/sparql-results+json, text/html;q=0.1")


class Tools(NamedTuple):
    server: Path
    client: Path
    lsof: Path
    threads: int
    suite: str
    library: Path | None = None
    password_limit_20: bool = False

    def env(self, db):
        env = environment(db)
        if self.library is not None:
            env["LD_LIBRARY_PATH"] = str(self.library)
        return env

    @property
    def graph(self):
        if not re.fullmatch("[A-Za-z0-9-]+", self.suite):
            raise ValueError("invalid graph suffix")
        return PROFILE["graph"].format(suite=self.suite)


def environment(db):
    # No inherited Virtuoso configuration, ODBC settings, plugin or loader paths.
    return dict(HOME=str(db), TMPDIR=str(db), PATH="/usr/bin:/bin:/usr/sbin:/sbin", LC_ALL="C")


def toolchain(path, threads, suite):
    server = path.resolve(strict=True)
    client = server.with_name("isql").resolve(strict=True)
    lsof = shutil.which("lsof")
    if server.name != "virtuoso-t" or not lsof:
        raise ValueError("need native virtuoso-t, adjacent isql and lsof")
    for exe in (server, client):
        with exe.open("rb") as stream:
            if stream.read(2) == b"#!":
                raise ValueError("use native Virtuoso executables")
    # Both binaries print usage with a nonzero exit on some platforms.
    def version(exe, pattern):
        result = subprocess.run([exe, "-?"], capture_output=True, text=True, timeout=15)
        match = re.search(pattern, result.stdout + result.stderr, re.M)
        if not match:
            raise ValueError("expected Virtuoso 7.2.17 and matching isql")
        return match[1]

    release = version(server, r"^Version (7\.2\.17\.\d+(?:-pthreads)?)\s")
    sql = version(client, r"^Version (07\.20\.\d+)\s")
    if release.split(".")[3].split("-")[0] != sql.split(".")[2]:
        raise ValueError("different Virtuoso and isql builds")
    return Tools(server, client, Path(lsof).resolve(), threads, suite), dict(
        version=VERSION, release=release, client=sql, binary_sha256=sha(server),
        client_sha256=sha(client), threads=threads, profile=PROFILE)


def fresh_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def config(threads, *, sql=None, http=None, timeout=180):
    """No SQL during initialization or serving. No HTTP during bulk loading."""
    if sql is not None and http is not None:
        raise ValueError("separate loader and HTTP listeners")
    if any(type(n) is not int or n < 1 for n in (threads, timeout)):
        raise ValueError("invalid budgets")
    for port in (sql, http):
        if port is not None and (type(port) is not int or not 1024 <= port <= 65535 or port in (1111, 8890)):
            raise ValueError("use a fresh unprivileged port")
    # Every file resolves inside the private database working directory.
    params = dict(DisableUnixSocket=1, DisableTcpSocket=int(sql is None),
                  AllowOSCalls=0, DirsAllowed="./.import" if sql else "./empty",
                  VADInstallDir="./empty", ThreadsPerQuery=threads,
                  NumberOfBuffers=PROFILE["buffers"], MaxDirtyBuffers=PROFILE["dirty"],
                  MaxQueryMem=PROFILE["query_memory"], CaseMode=2)
    if sql:
        params["ServerPort"] = f"127.0.0.1:{sql}"
    sections = dict(
        Database=dict(DatabaseFile="store.db", ErrorLogFile="store.log", LockFile="store.lck",
                      TransactionFile="store.trx", xa_persistent_file="store.pxa",
                      TempStorage="TempDatabase", Striping=0),
        TempDatabase=dict(DatabaseFile="temp.db", TransactionFile="temp.trx", Striping=0),
        Parameters=params, Replication=dict(ServerEnable=0),
    )
    if http:
        sections.update(HTTPServer=dict(ServerPort=f"127.0.0.1:{http}", ServerRoot="./empty",
                                        EnabledDavVSP=0, HTTPProxyEnabled=0),
                        URIQA=dict(DefaultHost=f"127.0.0.1:{http}", DynamicLocal=0),
                        SPARQL=dict(ResultSetMaxRows=PROFILE["rows"], MaxQueryExecutionTime=timeout))
    return "\n".join(f"[{name}]\n" + "".join(f"{k} = {v}\n" for k, v in fields.items())
                     for name, fields in sections.items())


def command(tools, db, phase, **options):
    path = db / f"{phase}.ini"
    with path.open("x") as stream:
        stream.write(config(tools.threads, **options))
    return [tools.server, "+foreground", "+configfile", path.name]


def bound(lsof, pid, port, *, env=None):
    result = subprocess.run([lsof, "-nP", "-a", "-p", str(pid), "-iTCP", "-sTCP:LISTEN", "-Fn"],
                            capture_output=True, text=True, timeout=5, env=env)
    if result.returncode == 1 and not result.stdout.strip():
        return False
    lines = result.stdout.splitlines()
    addresses = [s[1:] for s in lines if s.startswith("n")]
    if result.returncode or f"p{pid}" not in lines or addresses != [f"127.0.0.1:{port}"]:
        raise RuntimeError("Virtuoso does not own exactly one private loopback listener")
    return True


@contextmanager
def active(tools, db, phase, port, **options):
    argv = command(tools, db, phase, **options)
    with (db / (phase + ".log")).open("xb") as log:
        proc = subprocess.Popen(argv, cwd=db, env=tools.env(db), stdin=subprocess.DEVNULL,
                                stdout=log, stderr=log)
        try:
            until = time.monotonic() + 300
            while proc.poll() is None:
                if bound(tools.lsof, proc.pid, port, env=tools.env(db)):
                    yield proc
                    return
                if time.monotonic() >= until:
                    raise TimeoutError("Virtuoso listener timed out")
                time.sleep(0.1)
            raise RuntimeError(f"Virtuoso {phase} exited before readiness")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    raise RuntimeError("Virtuoso did not shut down cleanly") from None


def initialize(tools, db):
    # Disable all listeners until both built-in passwords have been replaced.
    # All output and credentials remain inside the short-lived build process.
    def fresh():
        if tools.password_limit_20:
            # 7.2.12 formats the offline DBA and DAV password arguments with %.20s.
            alphabet = string.ascii_letters + string.digits
            return "".join(secrets.choice(alphabet) for _ in range(20))
        return secrets.token_hex(16)

    password = fresh()
    args = command(tools, db, "init")
    for flags in (["+checkpoint-only"], ["+pwdold", "dba", "+pwddba", password, "+pwddav", fresh()]):
        result = subprocess.run([*args, *flags], cwd=db, env=tools.env(db), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        if result.returncode:
            raise RuntimeError("offline initialization failed")
    log = db / "store.log"
    messages = result.stdout + (log.read_bytes() if log.exists() else b"")
    if not all(role + b" password is changed" in messages for role in (b"DBA", b"DAV")):
        raise RuntimeError("offline account initialization unconfirmed")
    return password


def sql_failure(operation, result):
    # Never copy isql output, statements or argv. Only fixed-width codes and
    # locally assigned phase names survive this boundary.
    text = result.stdout.decode(errors="replace")
    state = re.search(r"(?m)^\s*\*\*\* Error\s+([0-9A-Z]{5})(?:\s|:)", text)
    code = re.search(r"(?:^|[\]\s])([A-Z]{2,4}[0-9]{3,4}):", text)
    return RuntimeError(f"Virtuoso SQL failed phase={operation} rc={result.returncode} "
                        f"sqlstate={state[1] if state else 'unknown'} code={code[1] if code else 'unknown'}")


def populate(tools, db, port, password):
    def sql(operation, statement):
        cmd = [tools.client, f"127.0.0.1:{port}", "dba", password, "exec=" + statement]
        result = subprocess.run(cmd, cwd=db, env=tools.env(db), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if result.returncode or b"*** Error" in result.stdout:
            raise sql_failure(operation, result)
        return result.stdout.decode(errors="replace")

    # The built-in endpoint needs only its stock SELECT role. Never grant
    # write privileges, create users, or use the DBA connection for queries.
    role = sql("role-check", "SELECT 'TL_READ_ONLY' FROM DB.DBA.SYS_USERS WHERE U_NAME='SPARQL' "
                             "AND user_has_role(U_NAME, 'SPARQL_SELECT') = 1 "
                             "AND user_has_role(U_NAME, 'SPARQL_UPDATE') = 0;")
    if not re.search(r"(?m)^\s*TL_READ_ONLY\s*$", role):
        raise RuntimeError("anonymous SELECT-only role unconfirmed")
    sql("register-input", f"ld_dir('./.import', 'graph.nt', '{tools.graph}');")
    with ThreadPoolExecutor(max_workers=tools.threads) as pool:
        workers = [pool.submit(sql, "bulk-load", "rdf_loader_run();") for _ in range(tools.threads)]
        for task in workers:
            task.result()
    sql("checkpoint", "checkpoint;")
    status = sql("load-check", "SELECT 'TL_LOAD_OK' FROM DB.DBA.load_list WHERE ll_state=2 AND ll_error IS NULL;")
    if not re.search(r"(?m)^\s*TL_LOAD_OK\s*$", status):
        raise RuntimeError("incomplete Virtuoso bulk load")
    count = sql("count", f"SPARQL SELECT (COUNT(*) AS ?n) FROM <{tools.graph}> WHERE {{ ?s ?p ?o }};")
    matches = re.findall(r"(?m)^\s*([0-9]+)\s*$", count)
    if len(matches) != 1:
        raise RuntimeError("cannot read loaded graph count")
    return int(matches[0])


def build(tools, source, db):
    (db / "empty").mkdir()
    staging = db / ".import"
    staging.mkdir()
    started = time.perf_counter_ns()
    staged = staging / "graph.nt"
    shutil.copyfile(source, staged)
    staged.chmod(0o400)
    stage_ns = time.perf_counter_ns() - started
    password = initialize(tools, db)
    port = fresh_port()
    with active(tools, db, "loader", port, sql=port):
        triples = populate(tools, db, port, password)
    staged.unlink()
    staging.rmdir()
    rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return dict(staging_ns=stage_ns, staged_bytes=source.stat().st_size, graph=tools.graph,
                triples=triples, select_only=True, loader_rss=rss * (1 if sys.platform == "darwin" else 1024))


def load(tools, source, db, out, timeout):
    from prep import MANIFEST

    return supervised_load(tools, source, db, out, timeout, MANIFEST["fixtures"][tools.suite]["distinct"])


def supervised_load(tools, source, db, out, timeout, distinct):
    db.mkdir(mode=0o700)
    # The shared supervisor enforces one deadline across all client and
    # server children, including offline provisioning and termination.
    cmd = [sys.executable, "-B", Path(__file__).resolve(), tools.server, tools.client, tools.lsof,
           str(tools.threads), tools.suite, source.resolve(), db.resolve()]
    info = run(cmd, out / "build", timeout, watch=db, env=environment(db))
    if info["status"] == "ok":
        result = json.loads((out / "build.out").read_bytes())
        info.update(result, bytes=usage(db)[0], peak_rss=max(info["peak_rss"], result["loader_rss"]))
        if (result["triples"] != distinct
                or not (db / "store.db").is_file() or not (db / "store.db").stat().st_size):
            info["status"] = "format_error"
    return info


@contextmanager
def serve(tools, db, timeout_s):
    port = fresh_port()
    path = "/sparql?" + urlencode({"default-graph-uri": tools.graph, "format": "application/sparql-results+json"})
    with active(tools, db, "http", port, http=port, timeout=timeout_s) as proc:
        yield f"http://127.0.0.1:{port}{path}", proc.pid


if __name__ == "__main__":
    server, client, lsof, threads, suite, source, db = sys.argv[1:]
    tools = Tools(Path(server), Path(client), Path(lsof), int(threads), suite)
    try:
        print(json.dumps(build(tools, Path(source), Path(db))))
    except Exception as exc:
        # A subprocess exception can contain credentials in its argv.
        print(str(exc) if type(exc) is RuntimeError else type(exc).__name__, file=sys.stderr)
        raise SystemExit(1) from None
