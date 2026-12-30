"""Derive paired totals from the independently replayed joint-degree packet."""
import csv
import hashlib
import json
from pathlib import Path
from statistics import mean


BASE = Path(__file__).resolve().parent
DATA = BASE / "data"


def require(test, message):
    if not test:
        raise ValueError(message)


def rows(name):
    with (DATA / name).open(encoding="ascii", newline="") as src:
        return list(csv.DictReader(src, delimiter="\t"))


def report():
    require(hashlib.sha256((DATA / "EVIDENCE.sha256").read_bytes()).hexdigest()
            == "cc00c6453bda1891d027110352d141a6d3f8aa7329b39c5b3cd89bbe95819911", "evidence pin")
    for line in (DATA / "EVIDENCE.sha256").read_text(encoding="ascii").splitlines():
        expected, leaf = line.split("  ")
        require(hashlib.sha256((DATA / leaf).read_bytes()).hexdigest() == expected, leaf)
    acquired = json.loads((DATA / "acquire-summary.json").read_text())
    timed = json.loads((DATA / "time-summary.json").read_text())
    proof = acquired["proof"]
    require(proof == timed["proof"] and acquired["complete"] and timed["complete"], "coverage")
    require(acquired["workers"] == len(rows("acquire-process.tsv")) == 9, "acquisition roster")
    require(acquired["input"] == timed["input"], "graph")
    edges = proof["totals"]["triples"]
    cells = sum(item["nnz"] for item in proof["selector"].values())
    require(cells == proof["queries"]["nnz"] == 3276390, "cell count")
    sparse = proof["files"]["wire/sparse.bin"][0]
    adaptive = proof["files"]["wire/adaptive.bin"][0]
    require(sparse - adaptive == 238711 and edges == 1253567798, "sizes")
    print("vertices counted in each role", proof["totals"])
    print("integer totals", proof["queries"])
    print("edges per cell", edges / cells)
    print("bytes", acquired["input"][0], proof["raw"][0], sparse, adaptive, proof["table"][0])
    sessions = rows("time-process.tsv")
    calls = rows("time-calls.tsv")
    require(len(sessions) == 12 and len(calls) == 36, "timing denominator")
    first = [(p["mode"], p["arm"]) for p in sessions if p["block"] == "1"]
    second = [(p["mode"], p["arm"]) for p in sessions if p["block"] == "2"]
    require(len(set(first)) == len(first) == 6 and first == second[::-1], "timing order")
    print("mode, arm, first ms, reverse ms, peak MiB, mean process s")
    checks = BASE.joinpath("README.md").read_text(encoding="utf-8")
    for mode in ("q11", "batch"):
        for arm in ("direct", "sparse", "adaptive"):
            subset = [p for p in sessions if (p["mode"], p["arm"]) == (mode, arm)]
            ms = []
            for process in subset:
                series = [r for r in calls if r["job"] == process["job"]]
                require([r["interval"] for r in series] == ["warmup", "measured", "measured"],
                        "process schedule")
                ms.append(mean(int(r["decode_ns"]) for r in series[1:]) / 1e6)
            rss = max(int(p["rss_bytes"]) for p in subset) / 2**20
            wall = mean(int(p["wall_ns"]) for p in subset) / 1e9
            name = "Q11" if mode == "q11" else "Batch"
            row = (f"| {name} | {arm.title()} | {ms[0]:,.2f} | {ms[1]:,.2f} | "
                   f"{rss:.2f} | {wall:.3f} |")
            require(row in checks, row)
            print(row)


if __name__ == "__main__":
    report()
