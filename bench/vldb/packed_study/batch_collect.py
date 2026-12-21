"""Collect the isolated one-batch diagnostic. No user queries or production executables."""
import argparse
from collections import Counter
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess

from batch_graph import FLAGS, nt, registration
from role_archive import read, store
from role_checks import records, require
from role_payload_collect import trial_source
from role_payload_plan import FREE
from role_release import digest


FIXED = "c48631c306fec0bea5100716d3c4611c66a551e631d57661e8d319a6801da103"


def attempt(binary, graph, assignment, folder):
    cache, n, shape, policy = assignment
    return diagnostic([binary, graph, str(cache), str(n), shape],
                      dict(FLAGS, TL_PACKED_SCRATCH=policy), folder)


def diagnostic(command, flags, folder):
    """One fresh diagnostic process with only the registered engine switches."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_"))}
    env.update(flags)
    folder.mkdir(mode=0o700)
    if shutil.disk_usage(folder).free < FREE:
        return dict(status="space_guard")
    try:
        result = subprocess.run(command, env=env, capture_output=True, timeout=20)
        status = "ok" if result.returncode == 0 else "process_error"
        raw, events = result.stdout, result.stderr
    except subprocess.TimeoutExpired as error:
        status, raw, events = "timeout", error.stdout or b"", error.stderr or b""
    except OSError:
        return dict(status="startup_failure")
    (folder / "trace").write_bytes(events)
    (folder / "output").write_bytes(raw)
    try:
        kept = [line for line in events.decode().splitlines() if line.startswith(("packed_", "probe_begin "))]
        samples = raw.decode().splitlines()
        records(kept + samples)
        return dict(status=status, events=kept, samples=samples)
    except ValueError:
        return dict(status="trace_failure", previous=status, stdout=sha256(raw).hexdigest(),
                    stderr=sha256(events).hexdigest())


def collect(source, loader, worker, revision, folder):
    trial = trial_source(source)
    plan = registration()
    require(digest(plan) == FIXED, "changed registration")
    folder.mkdir(mode=0o700)
    require(shutil.disk_usage(folder).free >= FREE, "space guard before setup")
    executable = trial.release(worker, "batch_probe", revision)
    trial.write(folder / "registration.json", plan)
    counts = Counter()
    with trial.build(loader, nt()) as (graph, snapshot):
        trial.write(folder / "setup.json", dict(snapshot=snapshot, worker=executable))
        for i, assignment in enumerate(plan["assignment"]):
            result = attempt(worker / "batch_probe", graph, assignment, folder / str(i))
            trial.write(folder / f"{i}.json", dict(assignment=assignment, **result))
            counts[result["status"]] += 1
            if (i + 1) % 16 == 0:
                print(i + 1, dict(counts), flush=True)
    require(trial.release(worker, "batch_probe", revision) == executable, "executable changed")
    trial.write(folder / "complete.json", dict(outcomes=counts, schedule=plan["schedule"]))


def archive(folder, output):
    plan = read(folder / "registration.json")
    require(digest(plan) == FIXED, "changed registration")
    rows = [read(folder / f"{i}.json") for i in range(len(plan["assignment"]))]
    study = dict(registration=plan, setup=read(folder / "setup.json"),
                 samples=rows, complete=read(folder / "complete.json"))
    store(study, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "loader", "worker", "folder", "output"):
        parser.add_argument(key, type=lambda s: Path(s).resolve())
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    collect(args.source, args.loader, args.worker, args.revision, args.folder)
    archive(args.folder, args.output)
