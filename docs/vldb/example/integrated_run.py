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


def invoke(folder, args, config):
    folder.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("TL_")}
    env.update(config, RAYON_NUM_THREADS="1")
    attempt = subprocess.run(args, env=env, capture_output=True, timeout=60)
    (folder / "stdout").write_bytes(attempt.stdout)
    (folder / "stderr").write_bytes(attempt.stderr)
    (folder / "status").write_text(str(attempt.returncode))
    return attempt.returncode


def capture(binary, dest):
    binary = binary.resolve(strict=True)
    plan = REGISTRATION.read_bytes()
    require(json.loads(plan) == registration(), "registration changed")
    dest.mkdir()
    manifest = dict(binary=checksum(binary.read_bytes()), plan=checksum(plan),
                    os=platform.system(), machine=platform.machine())
    (dest / "manifest.json").write_text(as_json(manifest) + "\n")
    attempts = 0
    for name, (content, graph) in graphs().items():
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
            for sample, (query, _) in tasks(graph).items():
                for mode, settings in POLICIES.items():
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
    capture(*map(Path, sys.argv[1:]))
