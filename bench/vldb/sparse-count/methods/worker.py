"""Acquisition child. Timed routines retain their registered source bytes."""
import base64
from contextlib import contextmanager
import hashlib
import http.client
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol as c


def now():
    return time.monotonic_ns()


def wait_stats(db):
    while not db.stats_ready():
        time.sleep(.01)


def binding(arm):
    sys.path.insert(0, str(c.PACKAGES))
    if arm == "TL":
        import triplelight as module
    else:
        import pyoxigraph as module
    c.require(Path(module.__file__).resolve().is_relative_to(c.PACKAGES.resolve()), "binding path")
    return module


def create(api, arm, db):
    if api == "embedded":
        mod = binding(arm)
        if arm == "TL":
            obj = mod.Database(db, initial=c.SOURCE)
            wait_stats(obj)
        else:
            obj = mod.Store(str(db))
            obj.bulk_load(path=c.SOURCE, format=mod.RdfFormat.N_TRIPLES)
            obj.optimize()
            obj.flush()
        del obj
        return
    if arm == "TL":
        steps = [[c.TL, "build-disk", c.SOURCE, db, "--build-external", "--orders=4",
                  "--build-memory-mb=512", f"--parallel-load={c.THREADS}"],
                 [c.TL, "verify", db, "--cache-mb=128", "--scratch="+str(db.parent)]]
    else:
        # Same CLI reader as the existing local load receipt.
        with c.SOURCE.open("rb") as triples:
            subprocess.run([c.OX,"load","--location",db,"--format","nt"],
                           check=True,stdin=triples)
        steps = [[c.OX,"optimize","--location",db]]
    for cmd in steps:
        subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL)


def native_command(arm, db, port):
    if arm == "TL":
        return [c.TL, "serve", db, str(port), "--disk", "--cache-mb=128"], "/sparql"
    return [c.OX, "serve-read-only", "--location", db, "--bind", f"{c.LOOPBACK}:{port}",
            "--timeout-s", "10"], "/query"


def request(port, path, text):
    payload = urlencode({"query":text}).encode()
    headers = {"Accept":"application/sparql-results+json",
               "Content-Type":"application/x-www-form-urlencoded", "Connection":"close"}
    conn = http.client.HTTPConnection(c.LOOPBACK,port,timeout=12)
    start = now()
    try:
        conn.request("POST",path,payload,headers)
        with conn.getresponse() as reply:
            data = reply.read(c.BODY+1)
            code = reply.status
            kind = reply.headers.get_content_type()
            length = reply.getheader("Content-Length")
    finally:
        conn.close()
    end = now()
    c.require(code==200 and kind in ("application/json","application/sparql-results+json"), "HTTP response")
    c.require(length is None or int(length)==len(data), "incomplete HTTP response")
    return start, end, data


def check_listener(records, pid, port):
    # Darwin reports a file descriptor even when just the PID was requested.
    fields = records.splitlines()
    c.require(len(fields) == 3 and fields[0] == f"p{pid}".encode()
              and fields[1][:1] == b"f" and fields[1][1:].isdigit()
              and fields[2] == f"n{c.LOOPBACK}:{port}".encode(), "listener ownership")


def ready(proc, arm, log, port):
    deadline = time.monotonic()+30
    while time.monotonic()<deadline:
        c.require(proc.poll() is None, "server exited before readiness")
        if arm == "TL":
            messages = os.pread(log.fileno(),65536,0)
            c.require(b"statistics failed" not in messages, "statistics failure")
            if b"statistics ready after" not in messages:
                time.sleep(.02)
                continue
        try:
            with socket.create_connection((c.LOOPBACK,port),timeout=.5):
                pass
        except OSError:
            time.sleep(.02)
            continue
        check = subprocess.check_output(["/usr/sbin/lsof","-nP","-a","-p",str(proc.pid),
                f"-iTCP@{c.LOOPBACK}:{port}","-sTCP:LISTEN","-Fpn"], timeout=5)
        check_listener(check, proc.pid, port)
        return
    raise TimeoutError("server readiness")


@contextmanager
def serve(arm, db, folder, lifecycle):
    with socket.socket() as probe:
        probe.bind((c.LOOPBACK, 0))
        port = probe.getsockname()[1]
    cmd, route = native_command(arm, db, port)
    with (folder/"server.log").open("x+b") as log:
        proc = subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=log,stderr=log)
        try:
            ready(proc,arm,log,port)
            lifecycle.update(port=port,pid=proc.pid,route=route,listener_verified=True)
            yield lambda text: request(port, route, text)
            c.require(proc.poll() is None,"server exited during requests")
        finally:
            if proc.poll() is None:
                proc.terminate()
            try:
                rc=proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise
            lifecycle["exit"]=rc
            c.require(rc in (0,-signal.SIGTERM),"server teardown")


@contextmanager
def embedded(arm, db, folder, lifecycle):
    mod=binding(arm)
    if arm=="TL":
        c.require((db/"CURRENT").is_file(), "absent TL image")
        obj=mod.Database(db)
        wait_stats(obj)
    else:
        obj=mod.Store.read_only(str(db))

    def fetch(text):
        start = now()
        if arm=="TL":
            data=obj.query_json(text).encode("utf-8")
        else:
            data=obj.query(text).serialize(format=mod.QueryResultsFormat.JSON)
        return start,now(),data

    try:
        yield fetch
    finally:
        del obj


def measure(api, job, db, out, expected):
    labels = job["labels"]
    queries = {q:(c.FIX/(q+".rq")).read_text() for q in labels}
    queries["gate"]=c.COUNT
    calls=[(-1,"gate")]+[(p,q) for p in (0,1) for q in labels]
    access = embedded if api=="embedded" else serve
    lifecycle = dict(api=api,arm=job['arm'],block=job['block'],start=now())
    with (out/"calls.jsonl").open("xb") as log, access(job["arm"],db,out,lifecycle) as fetch:
        lifecycle["ready"]=now()
        for phase,q in calls:
            start,end,body = fetch(queries[q])
            c.require(0<len(body)<=c.BODY,"body cap")
            row=dict(sample=phase,label=q,start=start,end=end,wire=hashlib.sha256(body).hexdigest(),
                     body=base64.b64encode(body).decode("ascii"))
            log.write(c.canonical(row))
            log.flush()
            c.exact(body,expected[q])
    lifecycle["end"]=now()
    with (out/"lifecycle.json").open("xb") as f:
        f.write(c.canonical(lifecycle))


def main(argv):
    mode, api, slot, directory, work = argv
    c.require(mode in ("create","measure") and api in ("embedded","http"), "worker mode")
    out = Path(directory)
    db = Path(work)/"db"
    path = out.parent/"plan.json"
    c.require(os.environ.get("SPARSE_ADMISSION") == c.sha(path), "admission")
    plan = c.decode(path.read_bytes())
    expected = "embedded" if plan["api"] == "rust-json" else plan["api"]
    c.require(api == expected and (mode == "create" or plan["api"] == api), "worker assignment")
    c.configure(plan["paths"])
    job = plan["schedule"][int(slot)]
    if mode=="create":
        create(api,job["arm"],db)
    else:
        measure(api,job,db,out,plan["counts"])


if __name__=="__main__":
    main(sys.argv[1:])
