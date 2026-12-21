#!/usr/bin/env python3
"""Build the operator holdouts on the pinned ingestion release and record all attempts."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

from donor_oracle import compare, digest, inventory, require

INGEST = "55fd50c1e349afde8d337f4d089cff0f5493d42e"
DATA = {
    "citations": "1c8a1fb09b45a21a7a976aaa3ee79ed2fdf4d6ccd6af538eae627853556a1645",
    "ontology": "b6dc78e275585fb709a7c20f51cc261b8f530da44dfeab771751d6576c29178c",
    "compact": "bfdf618c237b6cee359d1b9e321ba0a0a1f054d356fc298ea1c8339f24115ec2",
}
FLAGS = {"A": dict(TL_ADAPTIVE="all"),
         "AS": dict(TL_ADAPTIVE="all", TL_SHARED_POS="share", TL_POS_CALL_BYTES="64"),
         "AS0": dict(TL_ADAPTIVE="all", TL_SHARED_POS="share")}
OPTIONS = ["--build-external", "--orders=4", "--parallel-load=1", "--build-memory-mb=128"]


def build(graph, store, exe, flags):
    env = dict(PATH=os.environ["PATH"], RAYON_NUM_THREADS="1", TMPDIR=str(store.parent),
               TRIPLELIGHT_SCRATCH_DIR=str(store.parent), **flags)
    t = time.monotonic_ns()
    proc = subprocess.Popen([exe, "build-disk", graph, store, *OPTIONS], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _, status, usage = os.wait4(proc.pid, 0)
    proc.returncode = os.waitstatus_to_exitcode(status)
    return dict(returncode=proc.returncode, elapsed_ns=time.monotonic_ns()-t,
                cpu_s=usage.ru_utime+usage.ru_stime, rss_highwater=usage.ru_maxrss,
                files=inventory(store) if not proc.returncode else {})


def run(args):
    require((args.release / "revision").read_text().strip() == INGEST, "wrong ingestion release")
    exe = args.release / "triplelight"
    binary = digest(exe)
    args.output.mkdir()
    with (args.output / "build.jsonl").open("x") as out:
        for label, expected in DATA.items():
            graph = getattr(args, label)
            require(digest(graph) == expected, "changed graph")
            base = args.output / label
            base.mkdir()
            control = None
            for cell, flags in FLAGS.items():
                require(shutil.disk_usage(base).free >= 20 << 30, "insufficient space")
                row = dict(label=label, input_sha256=expected, cell=cell, flags=flags, options=OPTIONS,
                           revision=INGEST, binary_sha256=binary,
                           **build(graph, base/cell, exe, flags))
                print(json.dumps(row, sort_keys=True), file=out, flush=True)
                require(row["returncode"] == 0, "store failed")
                control = control or row["files"]
                compare(control, row["files"])
                print(label, cell, sum(f["size"] for f in row["files"].values()), flush=True)
            require(digest(graph) == expected and digest(exe) == binary, "changed source")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("release", *DATA, "output"):
        parser.add_argument(name, type=Path)
    run(parser.parse_args())
