"""Factorial FIFO owner experiment over the frozen flow and frontier cases."""

import argparse
import gzip
import json
import os
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path

from . import linear, physical
from .linear_inputs import ARTIFACTS, HERE, write_fixtures
from .linear_model import fixtures
from .validate import prove
from .window_model import DEEP, EXTRA, SHALLOW, settings
from .window_verify import verify_deep, verify_shallow

SOURCES = ("window.py", "window_model.py", "window_verify.py", "linear_check.py")
PANELS = {"shallow": ("flow", verify_shallow), "deep": ("linear", verify_deep)}


def matrix():
    return "".join(
        f"{i}\t{int(case.hit)}\t{label}\t{quota}\t{vertices}\t{work}\n"
        for i, case in enumerate(fixtures())
        for label, quota, vertices, work in settings(case)
    ).encode()


def registration():
    old_deep = linear.read_plan()
    old_shallow = physical.read_plan()
    grid = matrix()
    return dict(
        schema=1,
        sources={name: sha256((HERE / name).read_bytes()).hexdigest() for name in SOURCES},
        historical={
            name: sha256((ARTIFACTS / name).read_bytes()).hexdigest()
            for name in ("linear-plan.json", "linear.tsv.gz", "physical-plan.json", "physical.tsv.gz")
        },
        shallow=dict(
            input=old_shallow["input_sha256"],
            columns=physical.COLUMNS + EXTRA,
            arms=list(SHALLOW),
            tickets=2 * sum(old_shallow["fixtures"].values()) * len(SHALLOW),
        ),
        deep=dict(
            input=sha256(grid).hexdigest(),
            columns=old_deep["columns"] + EXTRA,
            arms=list(DEEP),
            tickets=2 * grid.count(b"\n") * len(DEEP),
        ),
    )


def read_plan():
    plan = json.loads((ARTIFACTS / "window-plan.json").read_bytes())
    prove(plan == registration(), "registration changed")
    return plan


def run(binary, directory):
    plan = read_plan()
    prove(shutil.disk_usage(directory.parent).free >= (15 << 30) + (256 << 20), "disk guard")
    directory.mkdir(mode=0o700)
    worker = linear.identity(directory, binary)
    results = {"worker": worker, "schema": 1}
    for name, (test, verify) in PANELS.items():
        folder = directory / name
        folder.mkdir(mode=0o700)
        target = folder / "output.tsv"
        env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_", "WDBENCH"))}
        env["RAYON_NUM_THREADS"] = "1"
        if name == "deep":
            write_fixtures(folder, json.loads((ARTIFACTS / "linear-plan.json").read_bytes()))
            source = folder / "matrix.tsv"
            source.write_bytes(matrix())
            env.update(WDBENCH_LINEAR_DIR=str(folder))
        else:
            source = folder / "input.tsv"
            source.write_bytes(b"".join(physical.line(case) for _, case in physical.corpus()))
            env.update(WDBENCH_FLOW_INPUT=str(source), WDBENCH_FLOW_OUTPUT=str(target))
        prove(shutil.disk_usage(directory).free >= (15 << 30) + (32 << 20), "disk guard")
        prove(sha256(source.read_bytes()).hexdigest() == plan[name]["input"], "input changed")
        with (folder / "worker.log").open("xb") as log:
            subprocess.run(
                [
                    binary,
                    "--ignored",
                    "--exact",
                    "--test-threads=1",
                    "--nocapture",
                    f"component::{test}::physical::registered_window",
                ],
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
            )
        with target.open("rb") as f:
            result = verify(f, plan[name]["tickets"])
        results[name] = result
        with (directory / f"window-{name}.tsv.gz").open("xb") as f:
            f.write(gzip.compress(target.read_bytes(), mtime=0))
        print(name, result["tickets"], "tickets verified", flush=True)
    with (directory / "window-summary.json").open("x") as f:
        print(json.dumps(results, sort_keys=True, indent=2), file=f)


def replay():
    plan = read_plan()
    results = json.loads((ARTIFACTS / "window-summary.json").read_bytes())
    worker = results["worker"]
    prove(
        len(bytes.fromhex(worker["revision"])) == 20 and len(bytes.fromhex(worker["sha256"])) == 32,
        "worker identity",
    )
    for name, (_, verify) in PANELS.items():
        with gzip.open(ARTIFACTS / f"window-{name}.tsv.gz", "rb") as f:
            current = verify(f, plan[name]["tickets"])
            prove(current == results[name], "window summary differs")
            print(name, current["tickets"], "tickets replayed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    subs.add_parser("plan")
    subs.add_parser("replay")
    launch = subs.add_parser("run")
    launch.add_argument("binary", type=Path)
    launch.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.action == "plan":
        print(json.dumps(registration(), sort_keys=True, indent=2))
    elif args.action == "run":
        run(args.binary.resolve(), args.directory.resolve())
    else:
        replay()


if __name__ == "__main__":
    main()
