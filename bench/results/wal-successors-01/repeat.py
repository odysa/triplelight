"""Reacquire raw grouped-query measurements in a fresh directory on macOS or Linux."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def fixture(action, path):
    subprocess.run([sys.executable, "-IBS", ROOT / "fixture/verify.py", action, path], check=True)


def jobs(plan, stage):
    for block, order in enumerate(plan[stage]):
        if sorted(order) != sorted(plan["arms"]):
            raise ValueError(f"invalid schedule in {stage} block {block}")
        for slot, arm in enumerate(order):
            yield f"{stage}-{block:02}-{slot}-{arm}", block, arm


def run(directory, block, arm, reader, inputs, images, timeout):
    directory.mkdir()
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", TZ="UTC", RAYON_NUM_THREADS="1")
    if arm == "B":
        env["TL_WAL_SEEK"] = "bounded"
    clock = "-l" if sys.platform == "darwin" else "-v"
    cmd = ["/usr/bin/time", clock, reader, images, inputs, directory / "out", str(block)]
    with (directory / "time.log").open("xb") as log, (directory / "calls.tsv").open("xb") as table:
        child = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=table, stderr=log,
                                 env=env, start_new_session=True)
        try:
            status = str(child.wait(timeout=timeout))
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait()
            status = "timeout"
    (directory / "status").write_text(status + "\n")
    return status == "0"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", choices=["grouped", "confirmation"])
    for name in ("original", "candidate", "inputs", "images", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    plan = json.loads((ROOT / args.study / "plan.json").read_bytes())
    readers = {arm: (args.original if arm == "A" else args.candidate).resolve()
               for arm in plan["arms"]}
    args.output.mkdir()

    def manifest():
        return {arm: hashlib.sha256(path.read_bytes()).hexdigest() for arm, path in readers.items()}

    before = manifest()
    (args.output / "binaries.json").write_text(json.dumps(before, indent=2) + "\n")
    if len(set(before.values())) != 2:
        raise ValueError("expected two different reader builds")
    fixture("inputs", args.inputs)
    fixture("images", args.images)
    for stage in ("qualification", "measured"):
        # Verify a whole stage after its last process to keep checks out of timed blocks.
        passed = {}
        for label, block, arm in jobs(plan, stage):
            passed[label] = run(args.output / label, block, arm, readers[arm],
                                args.inputs, args.images, plan["timeout_seconds"])
        fixture("images", args.images)
        fixture("inputs", args.inputs)
        if before != manifest():
            raise ValueError("reader changed")
        for label, ok in passed.items():
            if ok:
                try:
                    fixture("check", args.output / label / "out")
                except subprocess.CalledProcessError:
                    passed[label] = False
        failed = [label for label, ok in passed.items() if not ok]
        if failed:
            raise SystemExit(f"{stage} failed {failed}")
        print(stage, len(passed), "verified readers", flush=True)


if __name__ == "__main__":
    main()
