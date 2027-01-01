"""Recompute the grouped-join follow-up from published observations."""
import csv
import hashlib
from collections import Counter
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[1] / "results"
HERE = RESULTS / "embedded-star-groups-02"
PRIOR = RESULTS / "embedded-star-groups-01"


def read(path):
    with path.open() as source:
        return list(csv.DictReader(source, delimiter="\t"))


def signature(row):
    return tuple(row[k] for k in ("key", "path", "groups", "total", "sha256"))


def check(stage, panels, modes):
    rows = read(HERE / (stage + ".tsv"))
    if Counter(r["panel"] for r in rows) != panels:
        raise ValueError(stage)
    audit = [r for r in rows if r["panel"] == "audit"]
    if {signature(r) for r in audit if r["state"] == "ok"} != streams:
        raise ValueError("audit mismatch")
    seen = set()
    for r in rows:
        case = tuple(r[k] for k in ("panel", "trial", "mode", "key"))
        if case in seen or int(r["peak"]) > 2**20 or int(r["ns"]) <= 0:
            raise ValueError(case)
        seen.add(case)
        if r["state"] == "ok":
            if signature(r) not in successes or r["delivered"] != r["groups"]:
                raise ValueError(case)
        elif r["state"] not in ("memory", "timeout") or r["sha256"] != "-":
            raise ValueError(case)
    full = [r for r in rows if r["panel"] == "full"]
    for mode in modes:
        sample = [r for r in full if r["mode"] == mode]
        if {r["key"] for r in sample} != keys:
            raise ValueError(mode)
        states = Counter(r["state"] for r in sample)
        seconds = sum(int(r["ns"]) for r in sample) / 1e9
        rss, = {int(r["rss"]) for r in sample}
        print(stage, mode, dict(states), round(states["ok"] / seconds, 3),
              round(rss / 2**20, 2), max(int(r["peak"]) for r in sample))


for line in (HERE / "SHA256SUMS").read_text().splitlines():
    digest, name = line.split()
    if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != digest:
        raise ValueError(name)
reference = read(PRIOR / "stream1640.tsv")
successes = {signature(r) for r in reference if r["state"] == "ok"}
streams = {s for s in successes if s[1] == "stream"}
keys = {s[0] for s in streams}
if len(keys) != 29:
    raise ValueError("invalid #832 reference")
check("route1641", dict(audit=29, pilot=3, before=6, full=116, ab=84),
      ["ids-1", "ids-adaptive", "decode-1", "decode-adaptive"])
check("window1642", dict(audit=29, full=87, cross=36, batch=9, profile=12),
      ["decode-normal-1024", "decode-serial-1024", "decode-parallel-1024"])
