"""Run and preserve both observations of every fixed POS assignment."""
import argparse
from collections import Counter
from pathlib import Path
import shutil

from batch_collect import diagnostic
from overlap_graph import FLAGS, nt, registration
from role_archive import read, store
from role_checks import require
from role_payload_collect import trial_source
from role_payload_plan import FREE
from role_release import digest


FIXED = "053cfcb8c07a7e677d75d8ae3a5ae97b004a48b4d1caffdabbf7a3a7b9488289"


def collect(source, loader, worker, revision, folder):
    trial = trial_source(source)
    plan = registration()
    require(digest(plan) == FIXED, "changed endpoint registration")
    folder.mkdir(mode=0o700)
    require(shutil.disk_usage(folder).free >= FREE, "space guard before setup")
    executable = trial.release(worker, "overlap_probe", revision)
    trial.write(folder / "registration.json", plan)
    counts = Counter()
    with trial.build(loader, nt()) as (graph, snapshot):
        trial.write(folder / "setup.json", dict(snapshot=snapshot, worker=executable))
        for j, (i, cache, arm) in enumerate(plan["assignments"]):
            command = [worker / "overlap_probe", graph, str(cache), arm, *plan["queries"][i]["names"]]
            result = diagnostic(command, dict(FLAGS, TL_PACKED_OVERLAP=arm), folder / str(j))
            trial.write(folder / f"{j}.json", dict(assignment=[i, cache, arm], **result))
            counts[result["status"]] += 1
            if (j + 1) % 28 == 0:
                print(j + 1, dict(counts), flush=True)
    require(trial.release(worker, "overlap_probe", revision) == executable, "executable changed")
    trial.write(folder / "complete.json", dict(outcomes=counts, schedule=digest(plan["assignments"])))


def archive(folder, output):
    plan = read(folder / "registration.json")
    require(digest(plan) == FIXED, "changed registration")
    rows = [read(folder / f"{i}.json") for i in range(len(plan["assignments"]))]
    store(dict(registration=plan, setup=read(folder / "setup.json"),
               samples=rows, complete=read(folder / "complete.json")), output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "loader", "worker", "folder", "output"):
        parser.add_argument(key, type=lambda s: Path(s).resolve())
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    collect(args.source, args.loader, args.worker, args.revision, args.folder)
    archive(args.folder, args.output)
