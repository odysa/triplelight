"""Rotate independent Rust readers. Keep errors, incomplete row counts and digests."""

from pathlib import Path
import os
import subprocess
import sys

label = sys.argv[1]
modes = sys.argv[2].split(",")
passes = int(sys.argv[3])
queries = dict(enumerate(Path("extra.in").read_text().splitlines(keepends=True)))
procs = {}
try:
    for mode in modes:
        kind, n = mode.split("-")
        assert kind in ("one", "point", "split", "both")
        with open(f"{label}-{mode}.err", "x") as err:
            p = subprocess.Popen(
                ["bash", "page.sh", "allfull" + kind, "wide4off128", "bindings-1024"],
                env=dict(os.environ, SLOTS=n),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=err,
                text=True,
            )
        procs[mode] = p
        header = p.stdout.readline()
        if not header.startswith("key\tstate\t"):
            raise RuntimeError((mode, header))
    with open(label + ".tsv", "x") as out:
        print("trial\tpos\tmode\t" + header, file=out, end="", flush=True)
        for trial in range(passes):
            for j, q in enumerate(queries.values()):
                offset = (trial + j) % len(modes)
                for pos, m in enumerate(modes[offset:] + modes[:offset]):
                    p = procs[m]
                    print(q, file=p.stdin, end="", flush=True)
                    line = p.stdout.readline()
                    if not line.startswith(q.split("\t")[0] + "\t"):
                        raise RuntimeError((m, line))
                    print(trial, pos, m, line, sep="\t", end="", file=out, flush=True)
finally:
    for p in procs.values():
        p.stdin.close()
    statuses = [p.wait() for p in procs.values()]
    if any(statuses):
        raise RuntimeError(statuses)
