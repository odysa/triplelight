"""Reconcile optional grant costs and late-denial fallback against #859."""

import csv
import importlib
from pathlib import Path
import sys
from collections import Counter

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parent / "embedded-band-leaf-01"
sys.path.insert(0, str(BASE))
prior = importlib.import_module("verify")
require = prior.require


def table(path):
    with Path(path).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def main():
    known = {}
    counts = dict(
        line.split() for line in (BASE / "lexical/counts.txt").read_text().splitlines()
    )
    for r in table(BASE / "demand.tsv"):
        prior.check(r, known, counts, 12)
    old = table(BASE / "panel.tsv")
    for r in old:
        prior.check(r, known, counts, 2)
    keys = [x["key"] for x in old[::2]]
    require(len(set(keys)) == len(keys) == 240, "roster")
    data = table("panel.tsv")
    require(len(data) == 480, "panel")
    arms = ["demand", "grow"]
    for i, r in enumerate(data):
        j, pos = divmod(i, 2)
        require(
            (r["index"], r["pos"], r["mode"], r["key"])
            == (str(j), str(pos), arms[(j + pos) % 2], keys[j]),
            i,
        )
        prior.check(r, known, counts, 2)
    parts = []
    for m in arms:
        _, rss = prior.log("panel-" + m, keys)
        part = [r for r in data if r["mode"] == m]
        parts.append(part)
        peak = sum(int(r["peak"]) for r in part)
        print(m, *prior.summary(part), rss, round(peak / len(part), 2))
    pairs = list(zip(*parts, strict=True))
    print(sorted(Counter((a["state"], b["state"]) for a, b in pairs).items()))
    changes = [int(a["peak"]) - int(b["peak"]) for a, b in pairs]
    print(
        "smaller same larger",
        sum(x > 0 for x in changes),
        changes.count(0),
        sum(x < 0 for x in changes),
    )
    for a, b in pairs:
        if a["state"] != b["state"] or int(a["peak"]) < int(b["peak"]):
            print(a["key"], a["state"], b["state"], a["peak"], b["peak"])
    for name in ["demand", "grow", "tight/off", "tight/demand", "tight/grow"]:
        data = table(name + ".tsv")
        require([r["key"] for r in data] == list(counts), name)
        log, rss = prior.log(name, list(counts))
        print(name, rss)
        for r, part in zip(data, log.split("\nrequest ")[1:], strict=True):
            if name.startswith("tight/"):
                require(int(r["peak"]) <= 256 * 1024, r)
            if r["state"] == "ok" or r["path"] == "star":
                prior.check(r, known, counts, 12)
            else:
                require(
                    name == "tight/demand"
                    and r["state"] == "memory"
                    and int(r["rows"]) == 0,
                    r,
                )
            print(
                r["key"],
                r["path"],
                r["state"],
                r["rows"],
                r["peak"],
                [line for line in part.splitlines() if line.startswith("band_leaf ")],
            )


if __name__ == "__main__":
    main()
