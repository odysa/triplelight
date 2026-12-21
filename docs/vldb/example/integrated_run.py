"""Capture every CLI attempt for the integrated positive-path example."""

import json
import os
from pathlib import Path
import platform
import subprocess
import sys

from ..role_costs import require
from .integrated import (
    LAYOUTS, LOGS, ORDER, POLICIES, REGISTRATION, as_json,
    checksum, graphs, registration, tasks,
)
from . import threshold


def invoke(folder, args, config):
    folder.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("TL_")}
    env.update(config, RAYON_NUM_THREADS="1")
    attempt = subprocess.run(args, env=env, capture_output=True, timeout=60)
    (folder / "stdout").write_bytes(attempt.stdout)
    (folder / "stderr").write_bytes(attempt.stderr)
    (folder / "status").write_text(str(attempt.returncode))
    return attempt.returncode


def inputs(extra):
    if extra:
        for name, content, query, _ in threshold.fixtures():
            yield name, content, {"weighted": query}, threshold.CASES
    else:
        for name, (content, graph) in graphs().items():
            cases = {key: query for key, (query, _) in tasks(graph).items()}
            yield name, content, cases, POLICIES


def capture(binary, dest, extra=False):
    binary = binary.resolve(strict=True)
    plan = (threshold.PIN if extra else REGISTRATION).read_bytes()
    forecast = threshold.registration() if extra else registration()
    require(json.loads(plan) == forecast, "registration changed")
    dest.mkdir()
    manifest = dict(binary=checksum(binary.read_bytes()), plan=checksum(plan),
                    os=platform.system(), machine=platform.machine())
    (dest / "manifest.json").write_text(as_json(manifest) + "\n")
    attempts = 0
    for name, content, queries, policies in inputs(extra):
        nt = dest / (name + ".nt")
        nt.write_bytes(content)
        for layout, config in LAYOUTS.items():
            folder = dest / f"{name}-{layout}"
            folder.mkdir()
            db = folder / "store"
            code = invoke(folder / "build", [binary, "build-disk", nt, db, *ORDER], config)
            if code:
                print(name, layout, "build failed", code, file=sys.stderr)
                continue
            code = invoke(folder / "verify", [binary, "verify", db], {})
            if code:
                print(name, layout, "verify failed", code, file=sys.stderr)
                continue
            for sample, query in queries.items():
                for mode, settings in policies.items():
                    path = folder / (sample + "-" + mode)
                    logs = {var: str((path / (key + ".jsonl")).resolve())
                            for key, var in LOGS.items()}
                    code = invoke(path, [binary, "query", db, query, "--disk"], settings | logs)
                    if code:
                        print(name, layout, sample, mode, "failed", code, file=sys.stderr)
                    attempts += 1
    require(manifest["binary"] == checksum(binary.read_bytes()), "changed worker")
    print(attempts, "queries attempted")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--threshold", action="store_true")
    args = parser.parse_args()
    capture(args.binary, args.dest, args.threshold)
