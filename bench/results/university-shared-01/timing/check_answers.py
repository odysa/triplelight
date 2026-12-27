"""Check expected answers against regenerated integer columns without the Rust reader."""

from array import array
from bisect import bisect_left, bisect_right
import csv
import hashlib
import heapq
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
BASE = 1 << 22


def require(value, message):
    if not value:
        raise ValueError(message)


def axes():
    root = HERE.parent
    lineage = json.loads((root / "lineage.json").read_bytes())
    labels, forward, ranks, lift = runpy.run_path(str(root / "generate.py"))["columns"](True)
    require(ranks == lineage["ranks"], "graph differs")
    require(hashlib.sha256(lift).hexdigest() == ranks["lift_sha256"], "rank lift differs")
    backward = []
    for keys, record in zip(forward, lineage["ordered"], strict=True):
        reverse = array("Q", sorted((x % BASE) * BASE + x // BASE for x in keys))
        require(len(keys) == record["rows"], "wrong projection size")
        for col, order in ((keys, "pso"), (reverse, "pos")):
            require(hashlib.sha256(col).hexdigest() == record[order]["order_sha256"], "bad order")
        backward.append(reverse)
    return labels, forward, backward


def common(backward, args):
    lo, hi = args[:2]
    # Subject IDs lie below BASE. Clamp both ends before adding an object prefix.
    intervals = []
    for role, obj in zip(args[2::2], args[3::2], strict=True):
        data = backward[role]
        start = obj * BASE
        a, b = (bisect_left(data, start + min(x, BASE)) for x in (lo, hi))
        intervals.append((b - a, role, start, a, b))
    intervals.sort()
    _, role, start, a, b = intervals[0]
    total = 0
    for j in range(a, b):
        subject = backward[role][j] - start
        for _, r, offset, left, right in intervals[1:]:
            pos = bisect_left(backward[r], offset + subject, left, right)
            if pos == right or backward[r][pos] != offset + subject:
                break
        else:
            total += 1
    return total


def answer(graph, op, order, args):
    labels, forward, backward = graph
    if op == "intersection":
        return [common(backward, args)]
    reverse = order.index("O") < order.index("S")
    streams = backward if reverse else forward
    if op == "at":
        return list(divmod(streams[args[0]][args[1]], BASE))
    if op == "lower":
        return [bisect_left(streams[args[0]], tuple(args[1:]), key=lambda x: divmod(x, BASE))]
    # A fixed predicate is constant within its stream, so all six orders admit bisection.
    depth = int(op[-1]) if op.startswith("prefix") else 3
    target = tuple(args[:depth])
    count = 0
    candidates = []
    cap = 1 if op == "seek" else 17
    for label, col in zip(labels, streams, strict=True):

        def key(x, label=label):
            a, b = divmod(x, BASE)
            fields = {"P": label, "O": a if reverse else b, "S": b if reverse else a}
            return tuple(fields[k] for k in order[:depth])

        first = bisect_left(col, target, key=key)
        if op.startswith("prefix"):
            count += bisect_right(col, target, first, key=key) - first
        else:
            candidates.extend(key(x) for x in col[first : first + cap])
    if op.startswith("prefix"):
        return [count]
    return [v for row in heapq.nsmallest(cap, candidates) for v in row]


def verify(graph, rows):
    total = 0
    for number, r in enumerate(rows):
        require(r["id"] == str(number), "unexpected request position")
        got = answer(graph, r["operation"], r["order"], list(map(int, r["arguments"].split())))
        require(
            got == list(map(int, r["expected"].split())), f"independent answer mismatch at {number}"
        )
        total += 1
    return total


if __name__ == "__main__":
    require(len(sys.argv) == 2, "supply the released requests.csv")
    with Path(sys.argv[1]).open(encoding="ascii", newline="") as f:
        n = verify(axes(), csv.DictReader(f))
    require(n == 4542, "incomplete graph verification")
    print("OK", n)
