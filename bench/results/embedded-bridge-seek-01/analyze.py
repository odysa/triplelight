import csv
import math
import re
import sys
from pathlib import Path
from statistics import median

if not __debug__:
    raise RuntimeError("replay requires assertions")
folder = Path(sys.argv[1])
label = sys.argv[2]
modes = sys.argv[3].split(",")


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


per_mode = int(sys.argv[4]) * 10
audit = read(folder / "audit.tsv")
expected = {r["key"]: r["answer"] for r in audit}
assert len(expected) == 10
rows = read(Path(label + ".tsv"))
assert len(rows) == int(sys.argv[4]) * len(modes) * len(expected)
for i, r in enumerate(rows):
    cycle, pos = divmod(i, len(modes))
    trial, j = divmod(cycle, 10)
    key = list(expected)[j]
    mode = modes[(trial + j + pos) % len(modes)]
    assert (r["key"], r["mode"], r["trial"], r["pos"]) == (
        key,
        "decode-" + mode + "-1024",
        str(trial),
        str(pos),
    )
    assert (
        int(r["ns"]) > 0
        and r["state"] == "ok"
        and r["answer"] == expected[key]
        and r["spill"] == "0"
        and 0 < int(r["peak"]) <= 1048576
    ), r


def times(m, k=None):
    return [
        int(r["ns"]) / 1e6
        for r in rows
        if r["mode"] == "decode-" + m + "-1024" and (not k or r["key"] == k)
    ]


for m in modes:
    log = Path(label + "decode-" + m + "-1024.err").read_text()
    assert (
        "sha256=9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557" in log
    )
    assert log.count("support merge active") == (
        per_mode if m in ("direct", "skip") else 0
    )
    assert log.count("bridge_corrections active") == per_mode and "partial=" not in log
    decoded = re.findall(r"^decode (\S+) (\d+) (\d+) ", log, re.M)
    assert [(name, n) for name, n, _ in decoded] == [
        (r["key"], r["answer"].split(":")[0])
        for r in rows
        if r["mode"] == "decode-" + m + "-1024"
    ]
    assert all((int(n) > 0) == (int(ns) > 0) for _, n, ns in decoded)
    probes = log.count("weight probe active")
    if m == "pilot":
        votes = re.findall(
            r"^pilot guard=(\d+) groups=4096 original_ns=(\d+) probe_ns=(\d+) select=(true|false)$",
            log,
            re.M,
        )
        assert len(votes) == 12 and all(
            (int(a) > int(b)) == (v == "true") for _, a, b, v in votes
        )
        assert probes == 3 + sum(v == "true" for _, _, _, v in votes)
    else:
        assert probes == (per_mode if m == "hybrid" else 0)
    sizes = [int(x) for x in re.findall(r"entries=\d+ bytes=(\d+)", log)]
    assert sizes == [
        b + (16 * (n // 256) if m in ("skip", "indexed") else 0)
        for b, n in [(7906820, 6465182), (3408938, 2760849)]
    ], sizes
    builds = [int(x) / 1e9 for x in re.findall(r"^measure .* ns=(\d+)$", log, re.M)]
    assert len(builds) == 2 and min(builds) > 0
    t = sorted(times(m))
    print(
        m,
        "build s",
        round(sum(builds), 3),
        "q/s",
        round(len(t) * 1000 / sum(t), 3),
        "incl build",
        round(len(t) / (sum(t) / 1000 + sum(builds)), 3),
    )
    (rss,) = re.findall(r"(\d+)  maximum resident set size", log)
    print(
        m,
        sum(sizes),
        rss,
        "total s",
        round(sum(t) / 1000, 3),
        "p50/95/99",
        *[round(t[math.ceil(len(t) * p) - 1], 2) for p in (0.5, 0.95, 0.99)],
    )
for k in expected:
    results = [times(m, k) for m in modes]
    print(k, *[round(median(v), 3) for v in results])
    if len(results) == 2:
        print(
            "  indexed wins",
            sum(b < a for a, b in zip(*results)),
            "of",
            len(results[0]),
        )
