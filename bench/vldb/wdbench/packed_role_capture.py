"""Frozen synthetic-only panel. All public timing claims are out of scope."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import subprocess

from factor_filter_fixture import CASES, fixture, records
from factor_filter_trials import configure
from factor_compressed_trials import attempt
from factor_diagnostic import encoded, write
from factor_meter import Meter
from factor_panel import build, release
from factor_scope import digest, require


CACHES = (16, 32, 64, 256)
VARIANTS = ("fixed", "split", "roles", "both")
MODES = {f"{mb}-{policy}-{variant}": (mb, policy, variant)
         for mb in CACHES for policy in ("full", "hybrid", "fence")
         for variant in (("fixed",) if policy == "full" else VARIANTS)}


def controls(name, folder):
    cache, policy, variant = MODES[name]
    flags, limits = configure(policy + "64", folder)
    flags["TL_PACKED_LEDGER"] = "serial"
    if variant in ("roles", "both"):
        flags["TL_PACKED_SCRATCH"] = "roles"
    if variant in ("split", "both"):
        flags["TL_PACKED_BORROW"] = "split"
    return flags, dict(limits, cache_mb=cache)


def registration():
    jobs = [fixture(keys) for keys in CASES]
    questions = [dict(terms=keys, query=digest(job.query), live=live, answer=job.expected)
                 for keys, (job, live) in zip(CASES, jobs, strict=True)]
    order = [(i, mode) for i in range(len(CASES)) for mode in MODES]
    require(len(order) == 468)
    return dict(graph=digest(b"".join(records())), queries=questions,
                cache=CACHES, arms=list(MODES), attempts=len(order),
                schedule=digest(encoded(order)))


def collect(loader, worker, dest, free):
    source = Path(__file__).resolve().parents[3]
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source).decode().strip()
    require(not subprocess.check_output(["git", "status", "--porcelain"], cwd=source))
    stamp = release(worker, "wdbench-ids", revision)
    dest.mkdir(mode=0o700)
    fixed = registration()
    write(dest / "registration.json", fixed)
    meter, outcomes = Meter(), Counter()
    with build(loader, b"".join(records())) as (graph, snapshot), ThreadPoolExecutor(max_workers=1) as pool:
        write(dest / "setup.json", dict(snapshot=snapshot, worker=stamp))
        for i, keys in enumerate(CASES):
            job, _ = fixture(keys)
            for mode in MODES:
                name = dest / f"{i}-{mode}"
                if shutil.disk_usage(dest).free < free:
                    reply = dict(mode=mode, query=digest(job.query), reply=dict(status="space_guard"))
                else:
                    try:
                        reply = attempt(worker / "wdbench-ids", graph, name, mode, job, meter, pool,
                                        count=snapshot["triples"], configure_worker=controls)
                    except Exception as error:
                        reply = dict(mode=mode, query=digest(job.query), reply=dict(status="harness_error"),
                                     reason=repr(error))
                write(name.with_suffix(".json"), reply)
                outcomes[reply["reply"]["status"]] += 1
            print(i, dict(outcomes), flush=True)
    require(release(worker, "wdbench-ids", revision) == stamp)
    write(dest / "complete.json", dict(outcomes=outcomes, schedule=fixed["schedule"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("loader", type=Path)
    parser.add_argument("worker", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--free-bytes", type=int, default=0)
    args = parser.parse_args()
    collect(args.loader.resolve(), args.worker.resolve(), args.output.resolve(), args.free_bytes)
