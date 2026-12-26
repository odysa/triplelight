"""Local Fuseki 5.4.0, using the yago_http Maven closure and TDB2 command line."""
import os
from pathlib import Path
import subprocess

from inputs import digest, sha
from prep import classpath
from process import run, usage

MAIN = "org.apache.jena.fuseki.main.cmds.FusekiMainCmd"
# Same ordered classpath fingerprint as yago_http/local_engines.py.
JARS = "e3c270a054d9db64094fb480fca9764696cffae518fea8718ce1ad03ee7f3213"


def toolchain(path, threads, heap_mib):
    cp = classpath(path)
    jars = [Path(p) for p in cp.split(os.pathsep)]
    if not any(p.name == "jena-fuseki-main-5.4.0.jar" for p in jars):
        raise ValueError("use the yago_http/pom.xml classpath including Fuseki 5.4.0")
    fingerprint = digest(b"".join(bytes.fromhex(sha(p)) for p in jars))
    if fingerprint != JARS:
        raise ValueError(f"unexpected Fuseki classpath SHA-256 {fingerprint}")
    version = subprocess.check_output(["java", "-version"], stderr=subprocess.STDOUT, text=True)
    flags = [f"-XX:ActiveProcessorCount={threads}", f"-Xmx{heap_mib}m"]
    info = dict(version="5.4.0", java=version.splitlines()[0], jars_sha256=fingerprint,
                jar_count=len(jars), flags=flags, heap_mib=heap_mib, loader="phased")
    return ["java", *flags, "-cp", cp], info


def load(java, source, db, out, timeout):
    command = [*java, "tdb2.tdbloader", "--loader=phased", "--loc", db, source]
    result = run(command, out / "build", timeout, watch=db)
    if result["status"] == "error" and b"java.lang.OutOfMemoryError" in (out / "build.err").read_bytes():
        result["status"] = "oom"
    if result["status"] == "ok":
        result["bytes"] = usage(db)[0]
        stats = db / "Data-0001/stats.opt"
        result["stats"] = sha(stats) if stats.is_file() else None
        if not result["bytes"]:
            result["status"] = "error"
    return result


def server(java, db, port, timeout_s):
    command = [*java, MAIN, "--localhost", "--tdb2", f"--loc={db}",
               f"--port={port}", f"--timeout={1000 * timeout_s}", "/ds"]
    return command, "/ds/sparql"
