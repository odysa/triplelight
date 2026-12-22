"""One serial local worker at a time. Trace collection and processing are separate jobs."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import resource
import shutil

from batch_collect import diagnostic
from clip_plan import fixed, options, pairs
from overlap_graph import nt
from role_archive import read, store
from role_checks import require
from role_payload_collect import trial_source
from role_payload_plan import FREE
from role_release import digest


REGISTER = "5af7ef6f50b8ac60ba28ee760cd1205e963df5a1a7f708edbc3af20417ecc6bf"


def run(binary, graph, job, cases, dest, *, flags=None):
    stage, cache, _, arm, _ = job
    trace = stage == "diagnostic"
    if flags is None:
        flags = options(arm, trace)
    names = [",".join(p["a"]) + "/" + ",".join(p["b"]) for p in pairs(cases, job)]
    command = [binary, graph, str(cache), flags["TL_PACKED_OVERLAP"],
               "--first" if stage == "first" else "--four", *names]
    start = resource.getrusage(resource.RUSAGE_CHILDREN)
    result = diagnostic(command, flags, dest)
    stop = resource.getrusage(resource.RUSAGE_CHILDREN)
    if result["status"] != "ok":
        result["artifacts"] = {name: sha256((dest / name).read_bytes()).hexdigest()
                               for name in ("trace", "output") if (dest / name).is_file()}
    if not trace:
        result["user_us"] = round(1e6 * (stop.ru_utime - start.ru_utime))
        result["system_us"] = round(1e6 * (stop.ru_stime - start.ru_stime))
    return dict(job=job, **result)


def collect(source, loader, worker, revision, folder, *, plan=None, seal=REGISTER):
    if plan is None:
        plan, _ = fixed()
    require(digest(plan) == seal, "changed registration")
    trial = trial_source(source)
    folder.mkdir(mode=0o700)
    require(shutil.disk_usage(folder).free >= FREE, "space guard")
    stamp = trial.release(worker, "overlap_probe", revision)
    trial.write(folder / "registration.json", plan)
    counts = Counter()
    with trial.build(loader, nt()) as (graph, snapshot):
        trial.write(folder / "setup.json", dict(snapshot=snapshot, worker=stamp))
        for i, job in enumerate(plan["jobs"]):
            flags = plan["diagnostic" if job[0] == "diagnostic" else "processing"][job[3]]
            item = run(worker / "overlap_probe", graph, job, plan["cases"], folder / str(i), flags=flags)
            trial.write(folder / f"{i}.json", item)
            counts[item["status"]] += 1
            if (i + 1) % 32 == 0:
                print(i + 1, job[0], dict(counts), flush=True)
    require(trial.release(worker, "overlap_probe", revision) == stamp, "executable changed")
    trial.write(folder / "complete.json", dict(outcomes=counts, schedule=digest(plan["jobs"])))


def archive(folder, output, *, seal=REGISTER):
    plan = read(folder / "registration.json")
    require(digest(plan) == seal, "wrong registration")
    output.mkdir(mode=0o700)
    header = dict(registration=plan, setup=read(folder / "setup.json"), complete=read(folder / "complete.json"))
    for label, capture in (("physical", True), ("processing", False)):
        rows = [read(folder / f"{i}.json") for i, job in enumerate(plan["jobs"])
                if (job[0] == "diagnostic") == capture]
        store(dict(samples=rows, **header), output / (label + ".json.gz"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "loader", "worker", "folder", "output"):
        parser.add_argument(key, type=lambda s: Path(s).resolve())
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    collect(args.source, args.loader, args.worker, args.revision, args.folder)
    archive(args.folder, args.output)
