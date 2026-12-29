"""One fresh Rust IDs or loopback HTTP session on a registered page roster."""

import http.client
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

import pages
import design

if not __debug__:
    raise RuntimeError("Disable Python optimization to retain framing checks")


def record(row):
    return (
        json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode("ascii")


def dump(path, data):
    save_bytes(path, record(data))


def store_files(store):
    return {p.name: pages.file_hash(p) for p in sorted(store.iterdir())}


def clone(source, destination):
    store, expected = source
    shutil.copytree(store, destination)
    pages.require(store_files(destination) == expected, "store copy changed")


def save_bytes(path, body):
    with path.open("xb") as f:
        f.write(body)


def native_frame(pipe, out, sample, index):
    """Retain a partial native frame on any framing or worker clock failure."""
    head = trailer = body = b""
    try:
        head = pipe.readline(100)
        assert head.startswith(b"BODY ") and head.endswith(b"\n")
        assert head[5:-1].isdigit()
        size = int(head[5:-1])
        assert head == f"BODY {size}\n".encode("ascii")
        assert 0 < size <= (32 << 20)
        body = pipe.read(size)
        assert len(body) == size
        trailer = pipe.readline(180)
        tokens = trailer.split()
        assert (
            trailer.endswith(b"\n")
            and len(tokens) == 6
            and all(token.isdigit() for token in tokens)
        )
        ix, s, n, t, drop, start = map(int, tokens)
        assert trailer == f"{ix} {s} {n} {t} {drop} {start}\n".encode("ascii")
        assert (ix, s) == (index, sample) and t > 0
        return body, n, t, drop, start
    except BaseException:
        prefix = f"bad-frame-{sample}-{index}"
        for part, raw in (("header", head), ("body", body), ("trailer", trailer)):
            save_bytes(out / f"{prefix}.{part}", raw)
        raise


def wait(proc, out, web=False):
    if web:
        proc.terminate()
    pid, status, usage = os.wait4(proc.pid, 0)
    proc.returncode = os.waitstatus_to_exitcode(status)
    dump(
        out / "wait.json",
        dict(
            code=proc.returncode,
            utime=usage.ru_utime,
            stime=usage.ru_stime,
            peak_bytes=usage.ru_maxrss * (1024 if sys.platform == "linux" else 1),
            major=usage.ru_majflt,
            minor=usage.ru_minflt,
            reads=usage.ru_inblock,
            writes=usage.ru_oublock,
            voluntary=usage.ru_nvcsw,
            forced=usage.ru_nivcsw,
        ),
    )
    assert pid == proc.pid and proc.returncode == (-signal.SIGTERM if web else 0), (
        proc.returncode
    )


def deadline(sig, frame):
    raise TimeoutError("session guard")


def stop(proc, out):
    # On failure the normal wait4 receipt may never arrive. Retain the actual
    # engine exit alongside the separate Python worker exit in the phase root.
    terminated = proc.poll() is None
    forced = False
    if terminated:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            forced = True
            proc.kill()
            proc.wait()
    if not (out / "wait.json").exists():
        dump(
            out / "engine-exit.json",
            dict(code=proc.returncode, terminated=terminated, forced=forced),
        )


def embedded(out, db, keys, env, save, rust, requests, source):
    clone(source, db / "base-0")
    (db / "CURRENT").write_text("base-0\n")
    cmd = [
        rust / "embedded_bench",
        db,
        "ids",
        "passes",
        db.parent / "export",
        *requests,
    ]
    with (out / "stderr").open("xb") as e:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=e, env=env, bufsize=1024 * 128
        )
        try:
            with proc.stdout as pipe:
                for sample in range(2):
                    for i, key in enumerate(keys):
                        signal.alarm(150)
                        body, n, t, d, start = native_frame(pipe, out, sample, i)
                        try:
                            save(sample, i, key, t, d, start, body, native_rows=n)
                        except BaseException:
                            save_bytes(out / f"bad-native-{sample}-{i}.body", body)
                            raise
                        del body
                extra = pipe.read(100)
                if extra:
                    save_bytes(out / "bad-native-tail.body", extra)
                    raise RuntimeError("trailing native output")
                wait(proc, out)
        finally:
            stop(proc, out)


def web(out, db, keys, env, save, rust, requests, source):
    clone(source, db)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    cmd = [rust / "triplelight", "serve", db, str(port), "--disk", "--cache-mb=128"]
    reqs = [urllib.parse.urlencode({"query": p.read_text()}).encode() for p in requests]
    headers = {
        "Accept": "application/sparql-results+json",
        "Content-Type": "application/x-www-form-urlencoded",
        "Connection": "close",
    }
    with (out / "stderr").open("xb") as e:
        proc = subprocess.Popen(cmd, stdout=e, stderr=subprocess.STDOUT, env=env)
        try:
            end = time.monotonic() + 60
            while time.monotonic() < end:
                if proc.poll() is not None:
                    raise RuntimeError("server exited")
                if b"statistics ready after" in (out / "stderr").read_bytes():
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                            break
                    except OSError:
                        pass
                time.sleep(0.02)
            else:
                raise RuntimeError("server readiness")
            origin = time.perf_counter_ns()
            for s in range(2):
                for i, key in enumerate(keys):
                    signal.alarm(150)
                    q = reqs[i]
                    body = b""
                    start = time.perf_counter_ns()
                    c = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
                    try:
                        c.request("POST", "/sparql", body=q, headers=headers)
                        r = c.getresponse()
                        body = r.read((32 << 20) + 1)
                        t = time.perf_counter_ns() - start
                        assert len(body) <= 32 << 20
                        assert r.read(1) == b"" and r.isclosed()
                        declared = r.getheader("Content-Length")
                        if declared is not None:
                            assert (
                                declared.isascii()
                                and declared.isdigit()
                                and int(declared) == len(body)
                            )
                            assert r.getheader("Transfer-Encoding") is None
                        assert len(r.headers.get_all("Content-Type", [])) <= 1
                        assert r.getheader("Content-Encoding", "identity") == "identity"
                        media = (
                            r.getheader("Content-Type", "")
                            .split(";")[0]
                            .lower()
                            .strip()
                        )
                        save(
                            s,
                            i,
                            key,
                            t,
                            0,
                            start - origin,
                            body,
                            http_status=r.status,
                            media=media,
                        )
                    except BaseException as exc:
                        partial = body or getattr(exc, "partial", b"")
                        if isinstance(partial, bytes):
                            save_bytes(out / f"bad-http-{s}-{i}.body", partial)
                        raise
                    else:
                        del body
                    finally:
                        c.close()
            if proc.poll() is not None:
                raise RuntimeError("unhealthy server")
            wait(proc, out, True)
        finally:
            stop(proc, out)


def result(
    api, q, ix, ns, drop, start, body, *, native_rows=None, http_status=None, media=None
):
    require = pages.require
    require(type(ix) is int and type(ns) is int and ns > 0, "timing")
    require(
        type(start) is int and type(drop) is int and start >= 0 and drop >= 0,
        "clock bounds",
    )
    native = native_rows, http_status, media
    if api == "ids":
        require(record(native) == record([32, None, None]), "native row count")
    else:
        require(
            api == "http"
            and drop == 0
            and record(native)
            == record([None, 200, "application/sparql-results+json"]),
            "HTTP response",
        )
    pages.check_body(body, q, parse=False)
    return dict(
        index=ix,
        ordinal=q.ordinal,
        ns=ns,
        drop_ns=drop,
        start_ns=start,
        rows=32,
        native_rows=native_rows,
        http_status=http_status,
        media=media,
        size=len(body),
        body_sha256=q.body_sha256,
    )


def metadata(slot, queries):
    return {
        "slot": slot._asdict(),
        "order": [q.ordinal for q in queries],
        "env": design.settings(slot),
    }


def acquire(out, slot, queries, query_dir, rust, source):
    out.mkdir()
    meta = metadata(slot, queries)
    requests = [query_dir / (q.label + ".rq") for q in queries]
    for q, file in zip(queries, requests, strict=True):
        pages.require(file.read_bytes() == q.query, "query bytes")
    dump(out / "meta.json", meta)
    count = previous = 0
    started = time.perf_counter_ns()
    signal.signal(signal.SIGALRM, deadline)
    with (
        (out / "samples.jsonl").open("xb", buffering=0) as samples,
        (out / "bodies.bin").open("xb", buffering=0) as bodies,
    ):

        def save(s, i, q, t, d, stamp, body, **kwargs):
            nonlocal count, previous
            pages.require(
                (s, i) == divmod(count, len(queries)) and stamp >= previous,
                "order or clock",
            )
            pages.require(bodies.write(body) == len(body), "body write")
            row = result(slot.api, q, count, t, d, stamp, body, **kwargs)
            raw = record(row)
            pages.require(samples.write(raw) == len(raw), "log write")
            previous = stamp + t + d
            count += 1

        try:
            signal.alarm(150)
            with tempfile.TemporaryDirectory(dir=out) as scratch:
                collect = embedded if slot.api == "ids" else web
                collect(
                    out,
                    Path(scratch) / "db",
                    queries,
                    meta["env"],
                    save,
                    rust,
                    requests,
                    source,
                )
            pages.require(count == 2 * len(queries), "missing calls")
        except BaseException as exc:
            dump(
                out / "failure.json",
                dict(error=repr(exc), completed=count, planned=2 * len(queries)),
            )
            raise
        finally:
            signal.alarm(0)
            dump(
                out / "summary.json",
                dict(observed=count, elapsed_ns=time.perf_counter_ns() - started),
            )
