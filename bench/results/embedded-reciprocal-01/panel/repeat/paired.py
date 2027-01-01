"""Four blocks, two passes each. Mirror both query and treatment order."""

from contextlib import ExitStack
import os
from pathlib import Path
import random
import subprocess


def schedule():
    items = [17, 22, 26, 131, 150, 279, 3373]
    rng = random.Random(1708)
    for block in range(4):
        rng.shuffle(items)
        order = []
        for n in items:
            pair = ["packed", "project"]
            rng.shuffle(pair)
            order.extend((f"derived/{n}", m) for m in pair)
        yield from order
        yield from reversed(order)


def main():
    queries = dict(
        line.split("\t", 1) for line in Path("panel.in").read_text().splitlines()
    )
    with ExitStack() as stack:
        readers = {}
        for m in ["project", "packed"]:
            err = stack.enter_context(open(m + ".err", "x"))
            p = subprocess.Popen(
                ["bash", "page.sh", "allfullboth", "wide4off128", "bindings-1024"],
                env=dict(
                    os.environ, SECS="2", SLOTS="4096", MAP=m, MUTUAL="1", MIB="16"
                ),
                text=True,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=err,
            )
            readers[m] = p
            stack.callback(p.wait)
            stack.callback(p.stdin.close)
            header = p.stdout.readline()
            if not header.startswith("key\tpath\tstate\t"):
                raise RuntimeError(m)
        out = stack.enter_context(open("paired.tsv", "x"))
        print("mode\t" + header, file=out, end="", flush=True)
        for k, m in schedule():
            p = readers[m]
            print(k, queries[k], sep="\t", file=p.stdin, flush=True)
            r = p.stdout.readline()
            if r.split("\t")[0] != k:
                raise RuntimeError(m)
            print(m, r, sep="\t", file=out, end="", flush=True)


if __name__ == "__main__":
    main()
