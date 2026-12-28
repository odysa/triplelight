"""Run isolated diagnostics or a complete serial acquisition, then validate locally."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import design as d
import prepare
import audit


def profile(workers, portable):
    if sys.platform == "darwin":
        boot = subprocess.check_output(["/usr/sbin/sysctl", "-n", "kern.boottime"])
    elif portable and sys.platform.startswith("linux"):
        boot = Path("/proc/sys/kernel/random/boot_id").read_bytes()
    else:
        raise RuntimeError("recorded profile needs macOS, Linux requires explicit --portable")
    if not portable:
        d.need(sys.version_info[:2] == (3, 12), "recorded profile needs Python 3.12")
    d.need(os.getpriority(os.PRIO_PROCESS, 0) == 0, "expected ordinary scheduling priority")
    return dict(boot=d.digest(boot), platform=sys.platform, portable=portable,
                python=sys.version.split()[0], workers=d.binaries(workers))


def command(work, workers, study, destination, task):
    return [sys.executable, "-IBS", "-Werror", d.HERE / "session.py",
            work, workers, study, destination, task]


def measure(work, workers, study, portable):
    root = work / "measured" / study
    before = profile(workers, portable)
    root.mkdir(parents=True)
    d.save(root / "before.json", before)
    prefix = [] if portable else ["/usr/bin/time", "-l"]
    with (root / "completed").open("x", encoding="ascii") as ledger:
        for label, *_ in d.sessions(study):
            cmd = prefix + command(work, workers, study, root, label)
            with (root / (label + ".out")).open("xb") as out, (root / (label + ".log")).open("xb") as err:
                job = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=out, stderr=err)
            print(label, job.returncode, file=ledger, flush=True)
            job.check_returncode()
    after = profile(workers, portable)
    d.save(root / "after.json", after)
    d.need(before == after, "environment drift")
    print(study, "session plan complete, run export to audit answers")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    for action in ("diagnose", "measure", "export"):
        child = sub.add_parser(action)
        child.add_argument("work", type=Path)
        child.add_argument("study", choices=d.STUDIES)
        if action == "export":
            child.add_argument("output", type=Path)
        else:
            child.add_argument("workers", type=Path)
        if action == "measure":
            child.add_argument("--portable", action="store_true",
                               help="omit Darwin launcher statistics and mark as a different profile")
    a = cli.parse_args()
    work, study = a.work.resolve(), a.study
    answers = d.check_workload(work, study)
    d.check_store(work)
    prepare.require_reference(work, study, answers)
    if a.action != "export":
        workers = a.workers.resolve()
        d.need(d.binaries(workers) == d.read(work / "workers.json"), "worker change since setup")
    if a.action == "diagnose":
        destination = work / "diagnostics" / study
        destination.parent.mkdir(exist_ok=True)
        subprocess.run(command(work, workers, study, destination, "diagnostic"),
                       stdin=subprocess.DEVNULL, check=True)
    info = audit.diagnostics(work, study, answers)
    if a.action == "diagnose":
        print(study, len(info), "matching diagnostic records across APIs and passes")
    if a.action == "measure":
        measure(work, workers, study, a.portable)
        d.check_store(work)
        d.check_workload(work, study)
    if a.action == "export":
        audit.export(work, study, answers, info, a.output.resolve())


if __name__ == "__main__":
    main()
