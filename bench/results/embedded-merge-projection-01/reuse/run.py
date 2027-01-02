"""Rotate launch order and first reader on the connected tree panel."""

from contextlib import ExitStack
from pathlib import Path
import os
import subprocess
import sys
import shutil

label = sys.argv[1]
modes = ["base", "short", "both"]
t = int(sys.argv[2])
modes = modes[t:] + modes[:t]
source = Path("full.in").read_text().splitlines()
assert len(source) == 8 and len(modes) == 3
source = source * 3
with ExitStack() as stack:
    readers = {}
    for mode in modes:
        log = stack.enter_context(open(f"{label}-{mode}.err", "x"))
        p = subprocess.Popen(
            ["bash", "page.sh", "allfullboth", "wide4off128", "bindings-1024"],
            env=dict(
                os.environ,
                ARM="grow",
                CACHE="compact",
                MIB="16",
                SECS=os.environ.get("LIMIT","2"),
                SLOTS="demand", SHORT="1024",
                GUARDED="1",
                ROUTE="directed", ROWS="0" if mode=="base" else "1", PACK="1691,4612" if mode=="both" else "",
            ),
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=log,
        )
        readers[mode] = p
        stack.callback(p.wait)
        stack.callback(p.stdin.close)
        header = p.stdout.readline()
        assert header.startswith("key\tpath\tstate\t")
    out = stack.enter_context(open(f"{label}.tsv", "x"))
    print("index\tpos\tarm\t" + header, file=out, end="", flush=True)
    for i, q in enumerate(source):
        if shutil.disk_usage(".").free < 1 << 30:
            raise RuntimeError("scratch headroom")
        for pos, m in enumerate(modes[i % 3 :] + modes[: i % 3]):
            p = readers[m]
            print(q, file=p.stdin, flush=True)
            result = p.stdout.readline()
            if result.split("\t")[0] != q.split("\t")[0]:
                raise RuntimeError((i, m, result[:60]))
            print(i, pos, m, result, sep="\t", file=out, end="", flush=True)
assert all(p.returncode == 0 for p in readers.values())
