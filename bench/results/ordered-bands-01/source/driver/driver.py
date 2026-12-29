"""Local one-caller collector. One registration, traced gate and untraced trial."""

import fcntl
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
import traceback
import urllib.parse
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import panel as p


def until():
    t = int(os.environ["BAND_UNTIL"])
    assert t > 0
    return t


def remaining():
    left = until() - time.time()
    assert left > 0, "deadline reached"
    return left


def run_gate(d, name, cmd, cap=90, env=None):
    with (d / (name + ".stdout")).open("xb") as out, (d / (name + ".stderr")).open("xb") as err:
        try:
            proc = subprocess.run(cmd, stdout=out, stderr=err, env=env, timeout=min(cap, remaining()))
        except subprocess.TimeoutExpired:
            p.save(d / (name + ".exit"), 124)
            raise
        p.save(d / (name + ".exit"), proc.returncode)
        assert proc.returncode == 0, (name, proc.returncode)


def register(run, tree, release, log):
    d = run / "plan"
    d.mkdir()
    errors = []
    try:
        host = p.host()
        source = p.source(tree)
        source_id = p.fingerprint(source)
        prior = os.environ["BAND_SOURCE"]
        assert source_id == prior, "source changed since build"
        selectors = (tree / "crates/triplelight-exec/src/sequence/ordered.rs").read_text()
        assert all(f'"{v}"' in selectors for v in ("weighted", "guarded", "banded", "binned"))
        p.save(d / "sources.json", source)
        with zipfile.ZipFile(d / "source.zip", "x", zipfile.ZIP_DEFLATED) as z:
            for name, h in sorted(source.items()):
                raw = (tree / name).read_bytes()
                assert p.digest(raw) == h
                z.writestr(name, raw)
        assert p.source(tree) == source
        assert log.is_file() and log.stat().st_size
        shutil.copyfile(log, d / "build.log")
        shutil.copyfile(p.KIT / "intent.json", d / "intent.json")
        (d / "bin").mkdir()
        for name, relative in p.EXE.items():
            binary = release / relative
            if not binary.exists():
                binary = release / name
            h = p.sha(binary)
            assert os.access(binary, os.X_OK)
            shutil.copyfile(binary, d / "bin" / name)
            (d / "bin" / name).chmod(0o500)
            assert h == p.sha(d / "bin" / name) == p.sha(binary)
        inputs = p.snapshot(run)
        cmd = os.environ["BAND_BUILD"]
        assert cmd.strip()
        refs = p.cases(run)
        roster = [p.keys(refs, b) for b in (*p.GATES, *p.BLOCKS)]
        run_gate(
            d,
            "arq",
            [
                sys.executable,
                "-IBS",
                "-Werror",
                p.PANEL / "grade.py",
                "--data",
                run / "data",
                "--jena",
                run / "jena",
            ],
        )
        p.equal(inputs, p.snapshot(run))
        p.equal(host, p.host())
        p.save(
            d / "binding.json",
            dict(
                host=host,
                inputs=inputs,
                source_root=str(tree),
                source=source_id,
                source_before=prior,
                release=str(release.resolve()),
                command=cmd,
                binary=p.inventory(d / "bin"),
                roster=roster,
                diagnostic=list(p.jobs(True)),
                timed=list(p.jobs(False)),
            ),
        )
        import receipts as grade

        grade.plan(run, None, check_index=False)
    except BaseException:
        errors.append(traceback.format_exc())
    print(p.seal(d, errors), flush=True)


def snapshot_graph(d, run):
    name = "graph"
    run_gate(
        d,
        name,
        [
            run / "plan/bin/triplelight",
            "query",
            run / "store",
            "SELECT ?s ?p ?o WHERE { ?s ?p ?o }",
            "--disk",
            "--cache-mb=128",
        ],
        env=p.settings(None, False),
    )
    count = json.loads((run / "data/manifest.json").read_text())["triples"]
    p.validate_graph(run / "data/graph.nt", (d / (name + ".stdout")).read_bytes(), count)


def record(out, history, k, ref, body, ns, drop, rows, code, media):
    sha = p.digest(body)
    ok = (
        sha == ref["body_sha256"]
        and len(body) == int(ref["body_bytes"])
        and (
            (code == 200 and media == "application/sparql-results+json")
            if code is not None
            else rows == int(ref["rows"])
        )
    )
    item = dict(
        key=k,
        ordinal=len(history),
        ns=ns,
        drop_ns=drop,
        rows=rows,
        code=code,
        media=media,
        size=len(body),
        sha256=sha,
        ok=ok,
    )
    if not ok:
        (out / f"rejected-{len(history)}.json").write_bytes(body)
    history.append(item)
    with (out / "samples.jsonl").open("a") as log:
        print(p.canonical(item), file=log)


def native(out, order, refs, history):
    folder = out / "export"
    raw = (out / "stdout").read_text().splitlines()
    for j, (k, line) in enumerate(zip(order * 2, raw, strict=True)):
        fields = line.split()
        assert len(fields) == 5 and all(x.isdigit() for x in fields), line
        ix, s, n, ns, drop = map(int, fields)
        assert (s, ix) == divmod(j, len(order))
        record(
            out, history, k, refs[k], (folder / f"{ix}-{s}.json").read_bytes(), ns, drop, n, None, None
        )
    assert len(list(folder.iterdir())) == 2 * len(order)


def web(out, port, order, refs, forms, history):
    end = time.monotonic() + 20
    while time.monotonic() < end:
        if b"statistics ready after" in (out / "stderr").read_bytes():
            try:
                with socket.create_connection(("127.0.0.1", port), 0.3):
                    break
            except OSError:
                pass
        time.sleep(0.02)
    else:
        raise TimeoutError("HTTP readiness")
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/sparql-results+json",
        "Connection": "close",
    }
    for k in order * 2:
        body = b""
        start = time.monotonic_ns()
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        try:
            c.request("POST", "/sparql", forms[k], headers)
            r = c.getresponse()
            body = r.read((64 << 20) + 1)
            ns = time.monotonic_ns() - start
            assert len(body) <= 64 << 20 and r.read(1) == b"" and r.isclosed()
            if r.getheader("Content-Length"):
                assert len(body) == int(r.getheader("Content-Length"))
            media = r.getheader("Content-Type", "").split(";")[0].strip().lower()
            record(out, history, k, refs[k], body, ns, 0, None, r.status, media)
        except BaseException as e:
            (out / f"partial-{len(history)}.body").write_bytes(body or getattr(e, "partial", b""))
            raise
        finally:
            c.close()


def reap(proc, out, started):
    pid, status, usage = os.wait4(proc.pid, 0)
    elapsed = time.monotonic_ns() - started
    proc.returncode = os.waitstatus_to_exitcode(status)
    p.save(
        out / "wait.json",
        dict(
            pid=pid,
            started_ns=started,
            exit=proc.returncode,
            wall_ns=elapsed,
            peak_bytes=usage.ru_maxrss * (1024 if sys.platform == "linux" else 1),
            user_s=usage.ru_utime,
            sys_s=usage.ru_stime,
        ),
    )
    assert pid == proc.pid


def execute(out, run, job, refs, diagnostic):
    api, arm = job["api"], job["arm"]
    order = p.keys(refs, job["block"])
    queries = {k: run / "data/queries" / (k + ".rq") for k in order}
    ids = api == "ids"
    env = p.settings(arm, diagnostic)
    out.mkdir()
    p.save(out / "meta.json", dict(job=job, order=order, env=env))
    history = []
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        db = Path(tmp) / "db"
        shutil.copytree(run / "store", db / "base-0" if ids else db)
        if ids:
            (db / "CURRENT").write_text("base-0\n")
            cmd = [
                run / "plan/bin/embedded_bench",
                db,
                "ids",
                "passes",
                out / "export",
                *queries.values(),
            ]
        else:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            cmd = [run / "plan/bin/triplelight", "serve", db, str(port), "--disk", "--cache-mb=128"]
            forms = {
                k: urllib.parse.urlencode({"query": f.read_text()}).encode() for k, f in queries.items()
            }
        with (out / "stdout").open("xb") as stdout, (out / "stderr").open("xb") as stderr:
            allowance = min(90, remaining())
            started = time.monotonic_ns()
            proc = subprocess.Popen(
                cmd, env=env, stdout=stdout if ids else stderr, stderr=stderr, start_new_session=True
            )
            try:
                signal.setitimer(signal.ITIMER_REAL, allowance)
                if not ids:
                    web(out, port, order, refs, forms, history)
                    os.kill(proc.pid, signal.SIGTERM)
                reap(proc, out, started)
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
                if proc.returncode is None:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    reap(proc, out, started)
    assert proc.returncode == (0 if ids else -15)
    if ids:
        native(out, order, refs, history)
    assert len(history) == len(order) * 2 and all(x["ok"] for x in history)
    p.read_trace(out / "stderr", order, refs, arm, diagnostic)
    if ids:
        shutil.rmtree(out / "export")


def acquire(run, diag):
    import receipts as grade

    name = "diagnostic" if diag else "timed"
    d = run / name
    d.mkdir()
    errors = []
    try:
        pin = os.environ["BAND_PLAN"]
        b = grade.plan(run, pin)
        p.equal(p.host(), b["host"])
        refs = p.cases(run)
        deadline = until()
        gate = None if diag else os.environ["BAND_GATE"]
        p.save(d / "phase.json", dict(plan=pin, host=b["host"], gate=gate, until=deadline))
        if diag:
            snapshot_graph(d, run)
        else:
            grade.phase(run, b, True)
        with (d / "dispatch.jsonl").open("x", buffering=1) as log:
            for job in b[name]:
                p.equal(p.host(), b["host"])
                free = shutil.disk_usage(d).free
                assert free >= p.MIN_FREE
                remaining()
                print(
                    p.canonical(dict(job=job, free=free, utc=time.time_ns(), mono=time.monotonic_ns())),
                    file=log,
                )
                try:
                    execute(d / job["tag"], run, job, refs, diag)
                except Exception:
                    cause = traceback.format_exc()
                    errors.append([job["tag"], cause])
                    # Keep the cause even if a later interruption prevents the phase seal.
                    p.save(d / (job["tag"] + ".failure.json"), dict(job=job, reason=cause))
                    print("failed", job["tag"], file=sys.stderr, flush=True)
        remaining()
        p.equal(p.host(), b["host"])
        grade.plan(run, pin)
        if not diag:
            p.verify(run / "diagnostic", gate)
        grade.phase(run, b, diag, check_index=False)
    except BaseException:
        errors.append(["phase", traceback.format_exc()])
    print(p.seal(d, errors), flush=True)


def alarm(*_):
    raise TimeoutError("worker or campaign deadline")


if __name__ == "__main__":
    os.umask(0o077)
    signal.signal(signal.SIGALRM, alarm)
    # Lock a stable file in the kit without modifying it or the checkout.
    with (p.KIT.parent / "SHA256SUMS").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        op, base, *extra = sys.argv[1:]
        run = Path(base).resolve(strict=True)
        p.checked_files()
        if op == "fingerprint":
            assert not extra
            print(p.fingerprint(p.source(run)))
        else:
            remaining()
            assert shutil.disk_usage(run).free >= p.MIN_FREE
            if op == "register":
                tree, release, log = [Path(x).resolve(strict=True) for x in extra]
                register(run, tree, release, log)
            else:
                assert op in ("diagnostic", "timed") and not extra
                acquire(run, op == "diagnostic")
