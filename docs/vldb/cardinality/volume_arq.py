"""Two independent ARQ backends on the small public path packet."""
import argparse
from io import BytesIO
import json
from pathlib import Path

from . import java, volume_probe
from .volume_packet import packet
from audit_pack import parse, require
from prepare import digest

MEMORY = java.BENCH / "vldb/sp2/Sp2Reference.java"


def compile_memory(tool, directory):
    runtime = java.compile_java(tool, directory)
    java.execute(directory, "memory", ["javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC",
                                      "--release", "17", "-cp", runtime[-1], "-d", directory / "classes",
                                      MEMORY])
    return runtime


def wire(raw, triples, n, *, model=False):
    source = BytesIO(raw)
    require(source.readline() == f"ready {triples}\n".encode(), "wrong graph")
    for _ in range(n):
        header = source.readline(128)
        require(header.endswith(b"\n"), "truncated reference")
        status, ns, rows, size = header.decode("ascii").split()
        duration, count, length = map(java.numeric, [ns, rows, size])
        require(status in ("ok", "error", "timeout", "syntax", "oversized_bytes", "oversized_rows")
                and duration > 0 and (status == "ok") == (length > 0), "invalid frame")
        if model:
            require(count == 0, "unknown model framing")
        if status == "ok":
            body = source.read(length)
            require(len(body) == length, "short answer")
            data = parse(body)
            if not model:
                require(count == len(data["results"]["bindings"]), "wrong ARQ row count")
            yield status, body, None if model else count
        else:
            yield status, None, None
    require(source.read() == b"", "unused response")


def ask(directory, label, runtime, graph, triples, queries, *, model=False, timeout=120):
    require(all(q and "\n" not in q and "\r" not in q for q in queries), "ambiguous framing")
    payload = ("\n".join(queries) + "\n").encode()
    engine = ["Sp2Reference", graph, "5"] if model else [
        "HdtReference", graph, "5000", "100000", str(8 << 20), "0"]
    raw = java.execute(directory, label, [*runtime, *engine], payload, timeout)
    return wire(raw, triples, len(queries), model=model)


def experiment(tool, directory):
    directory.mkdir()
    runtime = compile_memory(tool, directory)
    files = packet()
    nt = directory / "graph.nt"
    nt.write_bytes(files["graph.nt"])
    hdt = directory / "graph.hdt"
    java.execute(directory, "dataset", [*runtime, "TinyHdt", nt, hdt])
    queries = [q for _, q, _ in volume_probe.requests()]
    triples = parse(files["manifest.json"])["triples"]
    arms = {}
    for name, path in (("arq", nt), ("hdt", hdt)):
        replies = ask(directory, name, runtime, path, triples, queries, model=name == "arq")
        arms[name] = volume_probe.compare(replies)
    return dict(version="4.3.2", dependency=java.PIN, manifest=digest(files["manifest.json"]),
                memory_sha256=digest(MEMORY.read_bytes()), arms=arms)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("tool", type=Path)
    args.add_argument("scratch", type=Path)
    options = args.parse_args()
    print(json.dumps(experiment(options.tool, options.scratch), sort_keys=True, indent=2))
