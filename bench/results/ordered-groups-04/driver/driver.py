"""Run one registered experiment with serialized workers, trace gates and a fresh output folder."""

import argparse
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
import protocol as p


def until():
    t = int(os.environ["CT302_UNTIL"])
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


def register(run, checkout, release, log, campaign):
    study = p.CAMPAIGNS[campaign]
    d = run / "plan"
    d.mkdir()
    errors = []
    try:
        host = p.host()
        source = p.source(checkout)
        source_id = p.fingerprint(source, study)
        prior = os.environ["CT302_SOURCE"]
        assert prior == source_id, "source changed since build"
        p.save(d / "sources.json", source)
        with zipfile.ZipFile(d / "source.zip", "x", zipfile.ZIP_DEFLATED) as z:
            for name, h in sorted(source.items()):
                raw = (checkout / name).read_bytes()
                assert p.digest(raw) == h
                z.writestr(name, raw)
        assert p.source(checkout) == source
        assert log.is_file() and log.stat().st_size
        shutil.copyfile(log, d / "build.log")
        shutil.copyfile(p.KIT / f"{study}.json", d / "intent.json")
        (d / "bin").mkdir()
        for name, relative in p.EXE.items():
            binary = release / relative
            h = p.sha(binary)
            assert os.access(binary, os.X_OK)
            shutil.copyfile(binary, d / "bin" / name)
            (d / "bin" / name).chmod(0o500)
            assert h == p.sha(d / "bin" / name) == p.sha(binary)
        inputs = p.snapshot(run)
        cmd = os.environ["CT302_BUILD"]
        assert cmd.strip()
        roster = {}
        for scale in p.SCALES:
            root = run / scale
            refs = p.cases(root)
            roster[scale] = [p.keys(refs, b) for b in range(-1, 8)]
            run_gate(
                d,
                scale + "-arq",
                [
                    sys.executable,
                    "-IBS",
                    p.PANEL / "grade.py",
                    "--data",
                    root / "data",
                    "--jena",
                    root / "jena",
                ],
            )
        p.equal(inputs, p.snapshot(run))
        p.equal(host, p.host())
        p.save(
            d / "binding.json",
            dict(
                campaign=campaign,
                host=host,
                inputs=inputs,
                source=source_id,
                source_before=prior,
                command=cmd,
                binary=p.inventory(d / "bin"),
                roster=roster,
                diagnostic=list(p.jobs(True, study)),
                timed=list(p.jobs(False, study)),
            ),
        )
        import receipts

        receipts.plan(run, None, campaign, check_index=False)
    except BaseException:
        errors.append(traceback.format_exc())
    print(p.seal(d, errors), flush=True)


def snapshot_graph(d, run, scale):
    root = run / scale
    name = scale + "-graph"
    run_gate(
        d,
        name,
        [
            run / "plan/bin/triplelight",
            "query",
            root / "store",
            "SELECT ?s ?p ?o WHERE { ?s ?p ?o }",
            "--disk",
            "--cache-mb=128",
        ],
        env=p.settings("W", False),
    )
    count = json.loads((root / "data/manifest.json").read_text())["triples"]
    p.validate_graph(root / "data/graph.nt", (d / (name + ".stdout")).read_bytes(), count)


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
        record(out, history, k, refs[k], (folder / f"{ix}-{s}.json").read_bytes(), ns, drop, n, None, None)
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
            exit=proc.returncode,
            wall_ns=elapsed,
            peak_bytes=usage.ru_maxrss * (1024 if sys.platform == "linux" else 1),
            user_s=usage.ru_utime,
            sys_s=usage.ru_stime,
        ),
    )
    assert pid == proc.pid


def execute(out, run, job, refs, diagnostic):
    scale, api, arm = job["scale"], job["api"], job["arm"]
    order = p.keys(refs, job["block"])
    queries = {k: run / scale / "data/queries" / (k + ".rq") for k in order}
    ids = api == "ids"
    env = p.settings(arm, diagnostic)
    out.mkdir()
    p.save(out / "meta.json", dict(job=job, order=order, env=env))
    history = []
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        db = Path(tmp) / "db"
        shutil.copytree(run / scale / "store", db / "base-0" if ids else db)
        if ids:
            (db / "CURRENT").write_text("base-0\n")
            cmd = [run / "plan/bin/embedded_bench", db, "ids", "passes", out / "export", *queries.values()]
        else:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            cmd = [run / "plan/bin/triplelight", "serve", db, str(port), "--disk", "--cache-mb=128"]
            forms = {k: urllib.parse.urlencode({"query": f.read_text()}).encode() for k, f in queries.items()}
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


def acquire(run, diag, campaign):
    import receipts

    name = "diagnostic" if diag else "timed"
    d = run / name
    d.mkdir()
    errors = []
    try:
        pin = os.environ["CT302_PLAN"]
        b = receipts.plan(run, pin, campaign)
        p.equal(p.host(), b["host"])
        refs = {s: p.cases(run / s) for s in p.SCALES}
        deadline = until()
        gate = None if diag else os.environ["CT302_GATE"]
        p.save(d / "phase.json", dict(plan=pin, host=b["host"], gate=gate, until=deadline))
        if diag:
            for s in p.SCALES:
                snapshot_graph(d, run, s)
        else:
            receipts.phase(run, b, True)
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
                    execute(d / job["tag"], run, job, refs[job["scale"]], diag)
                except Exception:
                    errors.append([job["tag"], traceback.format_exc()])
                    print("failed", job["tag"], file=sys.stderr, flush=True)
        remaining()
        p.equal(p.host(), b["host"])
        receipts.plan(run, pin, campaign)
        if not diag:
            p.verify(run / "diagnostic", gate)
        receipts.phase(run, b, diag, check_index=False)
    except BaseException:
        errors.append(["phase", traceback.format_exc()])
    print(p.seal(d, errors), flush=True)


def alarm(*_):
    raise TimeoutError("worker or campaign deadline")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("campaign", choices=p.CAMPAIGNS)
    commands = cli.add_subparsers(dest="op", required=True)
    commands.add_parser("fingerprint").add_argument("source", type=Path)
    for name in ("register", "diagnostic", "check", "timed", "grade", "failures"):
        parser = commands.add_parser(name)
        parser.add_argument("run", type=Path)
        if name == "register":
            for field in ("source", "release", "build_log"):
                parser.add_argument(field, type=Path)
        if name == "grade":
            parser.add_argument("output", type=Path)
    args = cli.parse_args()
    if args.op == "fingerprint":
        files = p.source(args.source.resolve(strict=True))
        print(p.fingerprint(files, p.CAMPAIGNS[args.campaign]))
        return
    run = args.run.resolve(strict=True)
    if args.op in {"grade", "failures", "check"}:
        import receipts

        if args.op == "grade":
            receipts.grade(run, args.output, args.campaign)
        elif args.op == "failures":
            receipts.failures(run, args.campaign)
        else:
            binding = receipts.plan(run, os.environ["CT302_PLAN"], args.campaign)
            data, _ = receipts.phase(run, binding, True)
            print("Admitted diagnostic calls", len(data))
        return
    remaining()
    assert shutil.disk_usage(run).free >= p.MIN_FREE
    signal.signal(signal.SIGALRM, alarm)
    # Lock this collector copy without writing to the source checkout.
    with Path(__file__).open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.op == "register":
            register(
                run,
                args.source.resolve(strict=True),
                args.release.resolve(strict=True),
                args.build_log.resolve(strict=True),
                args.campaign,
            )
        else:
            acquire(run, args.op == "diagnostic", args.campaign)


if __name__ == "__main__":
    os.umask(0o077)
    main()
