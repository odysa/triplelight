"""Alternate two persistent readers while retaining original request order."""

import os
import subprocess
import sys
from pathlib import Path
from contextlib import ExitStack
import shutil
import time

modes = ["off", "defer"]
label = sys.argv[1]
source = Path("full.in").read_text().splitlines()
source = [
    q
    for q in source
    if q.split("\t")[0]
    in (
        "multiple_bgps/385",
        "multiple_bgps/282",
        "multiple_bgps/283",
        "multiple_bgps/122",
        "paths/608",
    )
] * 6
if len(source) != 30:
    raise ValueError("unexpected roster")
with ExitStack() as stack:
    procs = {}
    for mode in modes:
        err = stack.enter_context(open(label + "-" + mode + ".err", "x"))
        p = subprocess.Popen(
            ["bash", "page.sh", "allfullboth", "wide4off128", "bindings-1024"],
            env=dict(
                os.environ,
                ARM=mode,
                MIB="16",
                SECS=os.environ.get("TIMEOUT", "2"),
                SLOTS="4096",
            ),
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=err,
        )
        procs[mode] = p
        stack.callback(p.wait)
        stack.callback(p.stdin.close)
        header = p.stdout.readline()
        if not header.startswith("key\tpath\tstate\t"):
            raise RuntimeError((mode, header))
    out = stack.enter_context(open(label + ".tsv", "x"))
    print("index\tpos\tmode\t" + header, file=out, end="", flush=True)
    for i, q in enumerate(source):
        if shutil.disk_usage(".").free < 2 << 30:
            raise RuntimeError("scratch headroom")
        for pos, m in enumerate(modes[:: 1 - 2 * (i % 2)]):
            p = procs[m]
            print(q, file=p.stdin, flush=True)
            result = p.stdout.readline()
            if result.split("\t")[0] != q.split("\t")[0]:
                raise RuntimeError((i, m, result[:60]))
            print(i, pos, m, result, sep="\t", file=out, end="", flush=True)
        if i % 100 == 0:
            print(i, time.time(), flush=True)
