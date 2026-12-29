"""One serial acquisition under a pinned assignment. No implicit rebuild, retry or restart."""

import argparse
from contextlib import suppress
from datetime import datetime, timezone
import http.client
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
from time import monotonic_ns
from types import SimpleNamespace
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "support"))
import worker
import protocol as p
from suite import require, digest, wire


def write(path, data):
    with path.open("xb") as out:
        out.write(data)


def freeze(args):
    cfg = {k: getattr(args, k) for k in (*p.RANGES, "scale", "pressure", "boundary_depth")}
    if cfg["cycles"] is None:
        cfg["cycles"] = 0 if cfg["pressure"] or cfg["boundary_depth"] else 1
    plan, data, cases = p.experiment(cfg, p.binaries(args.stock_bin, args.patch_bin))
    args.out.mkdir(mode=0o700)
    write(args.out / "graph.nt", data)
    write(args.out / "cases.json", wire(cases))
    write(args.out / "plan.json", wire(plan))
    print(digest(wire(plan)))


def host():
    boot = Path("/proc/sys/kernel/random/boot_id")
    u = os.uname()
    return dict(
        utc=datetime.now(timezone.utc).isoformat(),
        kernel=u.sysname,
        release=u.release,
        machine=u.machine,
        python=sys.version,
        cpu_count=os.cpu_count(),
        boot=p.sha(boot) if boot.exists() else None,
        affinity=sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
    )


def snapshot(folder):
    entries = {}
    require(folder.is_dir() and not folder.is_symlink(), "store")
    for x in sorted(folder.rglob("*")):
        require(not x.is_symlink() and (x.is_file() or x.is_dir()), "unusual store entry")
        if x.is_file():
            entries[str(x.relative_to(folder))] = dict(bytes=x.stat().st_size, sha=p.sha(x))
    require(entries, "empty snapshot")
    return entries


def initialize(plan, graph, out):
    env = p.environment(plan, out / "scratch")
    for step in ("build", "verify"):
        command = p.setup(plan, graph, out, step)
        rec = dict(argv=command, env=env)
        write(out / (step + ".launch"), wire(rec))
        with (
            (out / (step + ".stdout")).open("xb") as stdout,
            (out / (step + ".stderr")).open("xb") as stderr,
        ):
            result = subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                stdout=stdout,
                stderr=stderr,
                env=env,
                cwd=out,
                timeout=180,
                check=False,
            )
        write(out / (step + ".json"), wire(dict(rc=result.returncode)))
        require(result.returncode == 0, f"failed {step}")
    before = snapshot(out / "store")
    write(out / "snapshot.json", wire(before))
    return before


def kill_group(proc, sig):
    with suppress(ProcessLookupError):
        os.killpg(proc.pid, sig)


def finish(proc, abort, http_mode):
    if abort:
        kill_group(proc, signal.SIGKILL)
    elif http_mode:
        kill_group(proc, signal.SIGTERM)
    if proc.stdin:
        with suppress(BrokenPipeError):
            proc.stdin.close()
    try:
        if proc.returncode is not None:
            return dict(rc=proc.returncode, already_reaped=True)
        forced = False
        try:
            with worker.deadline(4):
                _, status, usage = os.wait4(proc.pid, 0)
        except worker.DeadlineExceeded:
            kill_group(proc, signal.SIGKILL)
            forced = True
            _, status, usage = os.wait4(proc.pid, 0)
        proc.returncode = os.waitstatus_to_exitcode(status)
        return dict(
            rc=proc.returncode,
            forced=forced,
            peak_rss_bytes=usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024),
            user_s=usage.ru_utime,
            system_s=usage.ru_stime,
        )
    finally:
        if proc.stdout:
            proc.stdout.close()


def exchange(proc, port, query, limit):
    t = monotonic_ns()
    try:
        with worker.deadline(limit):
            if port is None:
                rec, body = worker.embedded(proc, query, p.BYTES)
            else:
                rec, body = worker.post(port, query, p.BYTES, limit)
    except (worker.DeadlineExceeded, TimeoutError):
        rec, body = dict(status="client_timeout", aborted=True), None
    except worker.Oversized:
        rec, body = dict(status="oversized_bytes", aborted=True), None
    except (OSError, ValueError, EOFError, http.client.HTTPException) as exc:
        rec, body = dict(status="transport_error", aborted=True, reason=repr(exc)), None
    return rec, body, t, monotonic_ns()


def persist(out, body, folder="bodies"):
    if body is None:
        return None
    d = digest(body)
    path = out / folder / d
    if path.exists():
        require(path.read_bytes() == body, "answer digest collision")
    else:
        write(path, body)
    return d


def serve(plan, cases, out, job, pin):
    d = out / job["name"]
    d.mkdir()
    scratch = d / "scratch"
    scratch.mkdir()
    port = None
    http_mode = job["api"] == "http"
    if http_mode:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
    cmd = p.launch(plan, job, out, port)
    env = p.environment(plan, scratch, job)
    receipt = dict(pin=pin, job=job, argv=cmd, env=env, port=port, enter_ns=monotonic_ns())
    write(d / "launch.json", wire(receipt))
    timeout = plan["config"]["timeout"]
    args = SimpleNamespace(timeout=timeout, grace=3, startup_timeout=30, expected_triples=plan["triples"])
    readiness = worker.Worker(job["api"], cmd[0], args, str(scratch))
    stream = subprocess.DEVNULL if http_mode else subprocess.PIPE
    proc = None
    end = dict(attempted=0, safe=False, admissible=False)
    admitted = True
    aborted = True
    cursor = 0
    with (
        (d / "samples.jsonl").open("xb", buffering=0) as rows,
        (d / "stderr").open("xb", buffering=0) as log,
    ):
        try:
            proc = subprocess.Popen(
                cmd, env=env, cwd=d, start_new_session=True, stdin=stream, stdout=stream, stderr=log
            )
            readiness.proc = proc
            readiness.port = port
            end["pid"] = proc.pid
            readiness.await_ready()
            end["ready_ns"] = monotonic_ns()
            with (d / "stderr").open("rb", buffering=0) as reader:
                cursor = reader.seek(0, os.SEEK_END)
                end["initial_stderr"] = cursor
                for phase, name in p.calls(job):
                    case = cases[name]
                    rec, body, start, stop = exchange(
                        proc, port, case["query"].encode(), readiness.wall_limit
                    )
                    segment = reader.read()
                    cursor += len(segment)
                    if rec["status"] != "ok" and body is not None:
                        rec["failure_body"] = persist(out, body, "errors")
                        body = None
                    score = p.judge(job, case, rec, body, segment, plan["config"]["memory_mib"])
                    line = wire(
                        dict(
                            phase=phase,
                            case=name,
                            record=rec,
                            score=score,
                            start_ns=start,
                            end_ns=stop,
                            body=persist(out, body),
                            stderr_end=cursor,
                        )
                    )
                    require(rows.write(line) == len(line), "short sample write")
                    end["attempted"] += 1
                    admitted &= score["admissible"]
                    if rec.get("aborted"):
                        break
                else:
                    aborted = False
        except Exception:
            end["error"] = traceback.format_exc()
        finally:
            if proc:
                end.update(finish(proc, aborted, http_mode))
            end["leave_ns"] = monotonic_ns()
            stderr = (d / "stderr").read_bytes()
            end.update(log_sha=digest(stderr), samples_sha=p.sha(d / "samples.jsonl"))
            residue = stderr[: end.get("initial_stderr", 0)] + stderr[cursor:]
            expected = -int(signal.SIGTERM) if http_mode else 0
            end["safe"] = (
                not aborted
                and end.get("rc") == expected
                and end.get("forced") is False
                and b"DIAGONAL342" not in residue
            )
            end["admissible"] = end["safe"] and admitted
            write(d / "receipt.json", wire(end))
    return end


def read_diagnostics(plan, out):
    for job in plan["schedule"][: p.PREFLIGHT]:
        path = out / job["name"] / "samples.jsonl"
        with path.open("rb") as stream:
            for line in stream:
                row = p.read(line)
                yield dict(
                    api=job["api"], arm=job["arm"], case=row["case"], event=row["score"].get("event")
                )


def run(args):
    require(sys.platform in ("linux", "darwin"), "run on Linux or macOS")
    plan, cases = p.load(args.plan, args.pin, live=True)
    out = args.output.resolve()
    out.mkdir(mode=0o700)
    start = host()
    write(
        out / "start.json",
        wire(dict(pin=args.pin, plan=str(args.plan.resolve()), output=str(out), host=start)),
    )
    for d in ("bodies", "scratch", "errors"):
        (out / d).mkdir()
    final = dict(pin=args.pin, attempted=0, closed=0, assigned=plan["assigned"], admissible=True)
    try:
        before = initialize(plan, args.plan.resolve() / "graph.nt", out)
        for job in plan["schedule"]:
            if job["block"] and final["closed"] == p.PREFLIGHT and not final["admissible"]:
                final["blocked"] = "diagnostic_gate"
                break
            end = serve(plan, cases, out, job, args.pin)
            final["closed"] += 1
            final["attempted"] += end["attempted"]
            final["admissible"] &= end["admissible"]
            if final["closed"] == p.PREFLIGHT:
                errors = p.compare_markers(read_diagnostics(plan, out))
                final["comparison_errors"] = errors
                final["admissible"] &= not errors
        p.load(args.plan, args.pin, live=True)
        after = snapshot(out / "store")
        write(out / "snapshot-after.json", wire(after))
        require(after == before, "snapshot drift")
        final["rechecked"] = True
    except BaseException:
        final.update(admissible=False, error=traceback.format_exc())
        raise
    finally:
        final.update(host=host())
        write(out / "final.json", wire(final))
    print(wire(final).decode().strip())
    return 0 if final["admissible"] else 1


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser()
    sub = cli.add_subparsers(dest="cmd", required=True)
    reg = sub.add_parser("freeze")
    for arg in ("--stock-bin", "--patch-bin", "--out"):
        reg.add_argument(arg, required=True, type=Path)
    for name, default in dict(
        scale=1,
        pressure=0,
        boundary_depth=0,
        timeout=10,
        memory_mib=64,
        cache_mib=32,
        threads=1,
        cycles=None,
    ).items():
        reg.add_argument("--" + name.replace("_", "-"), type=int, default=default)
    trial = sub.add_parser("run")
    trial.add_argument("--plan", required=True, type=Path)
    trial.add_argument("--pin", required=True)
    trial.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    if args.cmd == "freeze":
        return freeze(args)

    def interrupt(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
