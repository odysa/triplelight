"""Capture only logical counters in serial worker processes. Never replace a failed trial."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
import shutil
import subprocess

from budget_plan import ARMS, TEST, plan
from role_archive import store
from role_checks import require
from role_release import digest


SEAL = "4771cdade622773bf2a2b2d3fbe84d14df383dc3865534b5321472e5a3342766"


def stamp(directory, revision):
    executable = directory / "budget_probe"
    require(re.fullmatch("[0-9a-f]{40}", revision) and
            (directory / "revision").read_text().strip() == revision, "invalid worker revision")
    return dict(revision=revision, sha256=sha256(executable.read_bytes()).hexdigest())


def worker(binary, arm, folder, study):
    folder.mkdir(mode=0o700)
    if shutil.disk_usage(folder).free < 15 << 30:
        return dict(arm=arm, status="space_guard", events=[])
    env = dict(study["flags"][arm], TL_BUDGET_FOLDER=str(folder))
    with (folder / "output").open("xb") as stdout, (folder / "trace").open("xb") as stderr:
        try:
            child = subprocess.run([binary, "--exact", TEST, "--nocapture"], env=env, cwd=folder,
                                   stdout=stdout, stderr=stderr, timeout=study["timeout_seconds"])
            status = "ok" if child.returncode == 0 else "exit_" + str(child.returncode)
        except subprocess.TimeoutExpired:
            status = "timeout"
    out, trace = [(folder / name).read_bytes() for name in ("output", "trace")]
    if status == "ok" and b"test result: ok. 1 passed;" not in out:
        status = "missing_test"
    result = dict(arm=arm, status=status)
    if status != "ok":
        result.update(output_hash=sha256(out).hexdigest(), trace_hash=sha256(trace).hexdigest())
    result["events"] = trace.decode().replace(str(folder), "<work>").replace(str(binary), "<worker>").splitlines()
    return result


def collect(directory, revision, folder, receipt):
    study = plan()
    require(digest(study) == SEAL and not receipt.exists(), "changed plan or occupied output")
    source = stamp(directory, revision)
    folder.mkdir(mode=0o700)
    results = []
    for arm in ARMS:
        row = worker(directory / "budget_probe", arm, folder / arm, study)
        results.append(row)
        print(arm, row["status"], len(row["events"]), flush=True)
    require(stamp(directory, revision) == source, "binary changed")
    outcomes = Counter(r["status"] for r in results)
    store(dict(worker=source, registration=study, outcomes=outcomes, results=results), receipt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worker", type=Path)
    parser.add_argument("revision")
    parser.add_argument("folder", type=Path)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    collect(args.worker.resolve(), args.revision, args.folder.resolve(), args.archive)
