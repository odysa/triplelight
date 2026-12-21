"""Run one ARQ model on Turtle and one independent PyOxigraph store on NT."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
import time

from prepare import CASES, CHECK, OX, digest, require
from runtime import Measured, Receipt, controls


ARQ = "216c4e5ce62690cd826465a7edd141b23b149afebada5418b99b8eecb14b2215"
TIMEOUT = 8
JVM = ["-Xmx512m", "-XX:ActiveProcessorCount=1"]


def oxigraph(source):
    import pyoxigraph as ox
    require(ox.__version__ == OX, "wrong PyOxigraph")
    db = ox.Store()
    db.load(path=source, format=ox.RdfFormat.N_TRIPLES)
    print(f"ready {len(db)}", flush=True)
    for query in sys.stdin:
        start = time.perf_counter_ns()
        try:
            body = db.query(query).serialize(format=ox.QueryResultsFormat.JSON)
            status = "ok"
        except (SyntaxError, ValueError, RuntimeError, OSError):
            status, body = "error", b""
        elapsed = time.perf_counter_ns() - start
        print(f"{status} {elapsed} 0 {len(body)}", flush=True)
        sys.stdout.buffer.write(body)
        sys.stdout.buffer.flush()


class Reference(Measured):
    def pipe_command(self):
        return self.binary


def subjects(java, source, triples):
    classpath = (java / "cp").read_text().strip()
    files = [Path(p) for p in classpath.split(os.pathsep)]
    require([digest(p) for p in files if p.name.startswith("jena-arq-")] == [ARQ], "unexpected ARQ jar")
    metadata = dict(arq=ARQ, jvm=JVM, pyoxigraph=OX, timeout=TIMEOUT,
                    dependencies_sha256=sha256("".join(map(digest, files)).encode()).hexdigest(),
                    java=subprocess.check_output(["java", "-version"], stderr=subprocess.STDOUT,
                                                 text=True).splitlines()[0])
    commands = {
        "arq": ["java", *JVM, "-cp", str(java) + os.pathsep + classpath, "Sp2Reference",
                source, str(TIMEOUT)],
        "ox": [sys.executable, "-B", __file__, "--ox", triples],
    }
    return metadata, commands


def run(args):
    receipt = Receipt(args.scale, args.output)
    metadata, commands = subjects(args.java, args.scale / "graph.ttl", args.scale / "graph.nt")
    receipt.save("references", **metadata)
    schedule = [("reference", q) for q in (*CASES, CHECK)]
    with controls({}):
        for name, command in commands.items():
            receipt.run("ref", command, receipt.args(TIMEOUT), Reference, schedule, engine=name)
    receipt.save("complete", epoch_ns=time.time_ns())


if __name__ == "__main__":
    if sys.argv[1:2] == ["--ox"]:
        oxigraph(Path(sys.argv[2]))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("java", type=Path)
        parser.add_argument("scale", type=Path)
        parser.add_argument("output", type=Path)
        run(parser.parse_args())
