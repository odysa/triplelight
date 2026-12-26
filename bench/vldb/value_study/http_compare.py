#!/usr/bin/env python3
"""Run one TripleLight release and a native HTTP peer in alternating loopback starts."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time
import urllib.request

import clients
import http_fuseki
import http_oxigraph
import http_virtuoso
from engines.measure import NoRedirect, wait_ready
from inputs import ARMS, POLICY, boot, clean_env, host, references, save, sha, texts
from prep import MANIFEST, check_answers, check_source, expected_answers
from run import counts, observe


def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("suite", choices=MANIFEST["fixtures"])
    p.add_argument("output", type=Path)
    for name in ("data", "release"):
        p.add_argument("--" + name, type=Path, required=True)
    peer = p.add_mutually_exclusive_group(required=True)
    peer.add_argument("--classpath", type=Path, help="Fuseki 5.4.0 Maven classpath file")
    peer.add_argument("--oxigraph", type=Path, help="Oxigraph 0.5.14 native CLI executable")
    peer.add_argument("--virtuoso", type=Path, help="native Virtuoso 7.2.17 virtuoso-t with adjacent isql")
    p.add_argument("--commit", required=True, help="full TripleLight source commit")
    p.add_argument("--arm", choices=ARMS, default="stratified-source")
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--memory", type=int, default=4096, help="TripleLight build budget in MiB")
    p.add_argument("--heap-mib", type=int, default=14336, help="Fuseki and TDB2 maximum Java heap")
    p.add_argument("--timeout", type=int, default=1800, help="seconds per build or verify process")
    p.add_argument("--trials", type=int, default=2)
    p.add_argument("--warm", type=int, default=4, help="even number of warm calls per query")
    args = p.parse_args()
    if min(args.trials, args.warm, args.threads, args.memory, args.heap_mib, args.timeout) <= 0 or args.warm % 2:
        p.error("positive budgets and even warm count required")
    if not re.fullmatch("[0-9a-f]{40}", args.commit):
        p.error("full release commit required")
    return args


def bind(args, queries, requests, peer, tool):
    suite = args.suite
    spec = MANIFEST["fixtures"][suite]
    expected = expected_answers(suite, queries)
    check_source(args.data / (suite + ".nt"), spec)
    refs, distinct = references(args.data, suite, queries, requests)
    check_answers(suite, refs, distinct, spec, expected, strict_wire=False)
    release = dict(commit=args.commit, server=sha(args.release / "triplelight"),
                   settings=list(ARMS[args.arm]), policy=POLICY.get(args.arm))
    return dict(protocol="http-peer-1", host=host(), suite=suite, order=list(queries),
                source=spec["source"], source_bytes=spec["source_bytes"], lines=spec["lines"],
                distinct=distinct, references=refs, release=release, **{peer: tool},
                arms=[args.arm, peer], threads=args.threads, build_mib=args.memory,
                cache_mib=6144, timeout_s=180, batch_timeout_s=args.timeout,
                warm=args.warm, trials=args.trials)


def listening(port):
    with socket.create_connection(("127.0.0.1", port), timeout=1):
        return True


@contextmanager
def serve(engine, binary, db, out, timeout_s):
    if engine is http_virtuoso:
        with engine.serve(binary, db, timeout_s) as ready:
            yield ready
        return
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    command, endpoint = engine.server(binary, db, port, timeout_s)
    with (out / "server.log").open("xb") as log:
        proc = subprocess.Popen(command, stdout=log, stderr=log, cwd=out)
        try:
            wait_ready(lambda: listening(port), 300, proc)
            yield f"http://127.0.0.1:{port}{endpoint}", proc.pid
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def peer_start(engine, binary, source, out, trial, slot, queries, plan):
    peer = plan["arms"][1]
    clean_env(plan["threads"])
    http = dict(queries=clients.grid(plan))
    record = dict(boot=boot(), trial=trial, slot=slot, arm=peer,
                  start_ns=time.monotonic_ns(), modes=dict(http=http))
    if record["boot"] != plan["host"]["boot"]:
        raise RuntimeError("boot changed")
    dest = out / "result.json"
    save(dest, record)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        db = Path(tmp) / "database"
        build = engine.load(binary, source, db, out, plan["batch_timeout_s"])
        record["build"] = build
        save(dest, record)
        print(plan["suite"], trial, slot, peer, build["status"], build.get("bytes"), flush=True)
        if build["status"] == "ok":
            session = serve(engine, binary, db, out, plan["timeout_s"])
            accept = plan[peer]["profile"]["accept"] if engine is http_virtuoso else clients.SPARQL_JSON
            record["modes"]["http"] = clients.drain_http(session, out, queries, plan, accept=accept)
    record["end_ns"] = time.monotonic_ns()
    save(dest, record)
    print(plan["suite"], trial, peer, counts(record["modes"]["http"]), flush=True)


def main():
    args = parse_args()
    os.umask(0o077)
    clean_env(args.threads)
    for key in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS"):
        os.environ.pop(key, None)
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect()))
    if args.virtuoso:
        peer, engine = "virtuoso", http_virtuoso
        binary, tool = engine.toolchain(args.virtuoso, args.threads, args.suite)
    elif args.oxigraph:
        peer, engine = "oxigraph", http_oxigraph
        binary, tool = engine.toolchain(args.oxigraph)
    else:
        peer, engine = "fuseki", http_fuseki
        binary, tool = engine.toolchain(args.classpath, args.threads, args.heap_mib)
    args.output = args.output.resolve()
    args.output.mkdir()
    requests = args.output / "requests"
    requests.mkdir()
    queries = texts(args.suite)
    plan = bind(args, queries, requests, peer, tool)
    save(args.output / "plan.json", plan)
    # Reuse the value-study build, verification, HTTP client and file layout.
    # There is just one TripleLight binary, also used for its own verification.
    args.main = args.candidate = args.release
    args.modes = ["http"]
    for trial in range(plan["trials"]):
        for slot, arm in enumerate(plan["arms"][::-1] if trial % 2 else plan["arms"]):
            out = args.output / f"{trial:02d}-{slot:02d}-{arm}"
            out.mkdir()
            if arm == peer:
                source = args.data / (args.suite + ".nt")
                peer_start(engine, binary, source, out, trial, slot, queries, plan)
            else:
                observe(args, plan, trial, slot, arm, queries, requests, out)


if __name__ == "__main__":
    main()
