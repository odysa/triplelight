"""Collect the unmodified two-pass counter streams and all path and plan logs."""

import json
import os
from pathlib import Path
import subprocess
import sys

from ..role_costs import require
from .cache_plan import METHODS, PLAN, SETTINGS, registration
from .integrated import LOGS, LAYOUTS, SOURCE, as_json, checksum
from .integrated_run import inputs


def files(db):
    return {p.name: dict(size=p.stat().st_size, sha256=checksum(p.read_bytes()))
            for p in sorted(db.iterdir()) if p.is_file()}


def capture(worker, build, first, follow, dest):
    plan = registration()
    require(json.loads(PLAN.read_bytes()) == plan, "registration changed")
    link = json.loads(build.read_bytes())
    require(link["revision"] == SOURCE and link["sha256"]["worker"] == checksum(worker.read_bytes())
            and link["sha256"]["source"] == plan["pins"]["cache_worker.rs"], "other build")
    dest.mkdir()
    result = dict(plan=checksum(PLAN.read_bytes()), link=link, images={})
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_"))}
    for extra, directory in ((False, first), (True, follow)):
        header = json.loads((directory / "manifest.json").read_bytes())
        require(link["sha256"]["cli"] == header["binary"], "unmatched builder")
        for name, content, queries, _ in inputs(extra):
            require(content == (directory / (name+".nt")).read_bytes(), "wrong graph")
            query = queries["weighted"]
            for layout in LAYOUTS:
                label = name + "-" + layout
                db = directory / label / "store"
                result["images"][label] = files(db)
                for key, settings in METHODS.items():
                    run = dest / (label + "-" + key)
                    run.mkdir()
                    logs = {var: str((run / (tag + ".jsonl")).resolve()) for tag, var in LOGS.items()}
                    proc = subprocess.run([worker.resolve(), db, query], capture_output=True,
                                          env=env | SETTINGS | settings | logs, timeout=plan["timeout_s"])
                    (run / "stdout").write_bytes(proc.stdout)
                    (run / "stderr").write_bytes(proc.stderr)
                    (run / "status").write_text(str(proc.returncode))
                    if proc.returncode:
                        print(label, key, proc.returncode, file=sys.stderr)
                require(files(db) == result["images"][label], "input changed")
    require(link["sha256"]["worker"] == checksum(worker.read_bytes()), "worker changed")
    (dest / "capture.json").write_text(as_json(result) + "\n")


if __name__ == "__main__":
    capture(*map(Path, sys.argv[1:]))
