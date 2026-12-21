"""Collect the registered paired instrumented requests on an isolated Darwin worker."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

from role_checks import require
from role_payload_plan import FREE, REVISION, WORKER, controls, digest, primary
from role_payload_transfer import CONTROLS, transfer


def trial_source(folder):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=folder).decode().strip()
    require(git("rev-parse", "HEAD") == REVISION and not git("status", "--porcelain"),
            "use clean pinned capture source")
    sys.path.insert(0, str(folder / "bench/vldb/wdbench"))
    import packed_role_capture
    require(Path(packed_role_capture.__file__).resolve().is_relative_to(folder), "wrong harness")
    return packed_role_capture


def plan(panel):
    if panel == "primary":
        arms, fixed = list(controls()), primary()
        expected = "17129baf42591c8c1034d777d459788677d6c9b8069e2e43921b9a41b34158ec"
    else:
        require(panel == "transfer", "panel")
        arms, fixed = CONTROLS, transfer()
        expected = "d9e5fcf3716403a4130a5c4e3e44795dcbcec687a1869acb0befa4e1d0698010"
    require(digest(fixed) == expected, "registration changed")
    return fixed, arms


def options(trial, folder, arm, graph, count):
    folder.mkdir(mode=0o700)
    raw = folder / "trace"
    raw.touch(exist_ok=False)
    flags, limits = trial.configure(("full" if arm.policy == "cursor" else arm.policy) + "64", folder)
    flags.update(arm.switches())
    limits["cache_mb"] = arm.cache
    return SimpleNamespace(**limits, folder=folder, trace=raw, flags=flags, arm=arm.label(),
                           store=graph, expected_triples=count)


def published(args):
    flags = {key: value for key, value in args.flags.items()
             if key.startswith(("TL_", "TRIPLELIGHT_", "RAYON_NUM_THREADS"))}
    flags["TL_REPR_LOG"] = "decisions"
    return dict(flags=flags, cache=args.cache_mb, timeout=args.timeout, grace=args.grace,
                memory=args.memory_mb, startup=args.startup_timeout,
                max_rows=args.max_rows, max_bytes=args.max_bytes)


def observe(meter, proc):
    if proc is not None and proc.poll() is None:
        try:
            return meter.observe(proc.pid)
        except OSError:
            return None
    return None


def failure(reason):
    return dict(reply=dict(status=reason), samples=[])


def one_query(live, job, pool, meter):
    from factor_compressed_trials import Resident
    watcher = Resident(meter)
    before = observe(meter, live.proc)
    reply, body = live.monitored(job.query, pool, watcher)
    after = observe(meter, live.proc)
    return dict(reply=reply, body=None if body is None else body.hex(),
                samples=watcher.samples, before=before, after=after)


def pair(binary, args, job, pool, meter):
    from factor_compressed_trials import ObservedTrial
    from worker import session
    from budget_report import finish
    packet = dict(options=published(args), samples=[], shutdown="aborted", starts=0)
    samples = packet["samples"]
    if shutil.disk_usage(args.folder).free < FREE:
        samples.append(failure("space_guard"))
    else:
        try:
            with session("ids", binary, args, ObservedTrial) as live:
                try:
                    live.start()
                    for _ in range(2):
                        if shutil.disk_usage(args.folder).free < FREE:
                            samples.append(failure("space_guard"))
                            break
                        record = one_query(live, job, pool, meter)
                        samples.append(record)
                        record["offset"] = args.trace.stat().st_size
                        if record["reply"]["status"] != "ok" or live.proc is None:
                            break
                    if live.proc is not None:
                        finish(live)
                        packet["shutdown"] = "complete"
                finally:
                    packet["starts"] = live.starts
        except Exception as error:
            # Preserve typed failure and private detail. Never rerun an aborted warm assignment.
            packet["reason"] = repr(error)
            if len(samples) < 2:
                samples.append(failure("startup_failure" if not samples else "harness_error"))
            packet["shutdown"] = "failed"
    if len(samples) == 1:
        samples.append(failure("no_warm"))
    return packet


def collect(panel, source, loader, worker, dest):
    trial = trial_source(source)
    fixed, arms = plan(panel)
    stamp = trial.release(worker, "wdbench-ids", WORKER)
    dest.mkdir(mode=0o700)
    require(shutil.disk_usage(dest).free >= FREE, "space guard before graph setup")
    trial.write(dest / "registration.json", fixed)
    meter, outcomes = trial.Meter(), Counter()
    with trial.build(loader, b"".join(trial.records())) as (graph, snap), ThreadPoolExecutor(max_workers=1) as pool:
        require(snap["graph"] == fixed["graph"] and snap["triples"] == 38497, "fixture mismatch")
        trial.write(dest / "setup.json", dict(snapshot=snap, worker=stamp))
        for i, spec in enumerate(fixed["queries"]):
            job, live = trial.fixture(spec["terms"])
            require((trial.digest(job.query), job.expected, live) ==
                    (spec["query"], spec["answer"], spec["live"]), "wire request mismatch")
            for arm in arms:
                base = dest / f"{i}-{arm.label()}"
                args = options(trial, base, arm, graph, snap["triples"])
                packet = pair(worker / "wdbench-ids", args, job, pool, meter)
                packet.update(i=i, mode=arm.label(), query=trial.digest(job.query))
                trial.write(base.with_suffix(".json"), packet)
                outcomes.update(sample["reply"]["status"] for sample in packet["samples"])
            print(i, dict(outcomes), flush=True)
    require(trial.release(worker, "wdbench-ids", WORKER) == stamp and sum(outcomes.values()) == fixed["attempts"],
            "incomplete panel or binary change")
    trial.write(dest / "complete.json", dict(outcomes=outcomes, schedule=fixed["schedule"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=("primary", "transfer"))
    for name in ("source", "loader", "worker", "dest"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    collect(**vars(parser.parse_args()))
