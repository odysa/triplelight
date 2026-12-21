"""Verify the same-binary POS comparison and emit data for Figure 3."""

import gzip
import json
from math import fsum, isclose
from pathlib import Path
from statistics import median
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2] / "bench/results/shared-layout-v2"
ARMS = {
    "filtered": ("Filtered", "filter"),
    "combined": ("Shared", "share"),
    "balance": ("Partial", "balance"),
    "budget": ("Priced", "budget"),
    "adaptive": ("Local", "off"),
}


def require(condition, why):
    if not condition:
        raise ValueError(why)


class Point(NamedTuple):
    name: str
    pos: int
    store: int
    reads: int
    first: float
    repeat: float
    peak: int
    launches: tuple


def observe(rows, arm, summary):
    """One process starts per query and direction of the mirrored sweep."""
    expected = summary["typed"]
    queries = [r for r in rows if r["arm"] == arm and r.get("mode") == "http"]
    require(len(queries) == 12 * len(expected), "HTTP denominator")
    visits = [[] for _ in range(2)]
    pooled = {}
    for query, answer in expected.items():
        trials = [r for r in queries if r["query"] == query]
        require([r["repeat"] for r in trials] == list(range(6)) * 2, "two complete launches")
        for launch, group in enumerate([trials[:6], trials[6:]]):
            require(all(r["typed"] == answer and r["status"] == "ok" and
                        r["start"] == 1 and r["resident_bytes"] == 0 and
                        r["startup_ns"] == group[0]["startup_ns"] for r in group),
                    "result or launch drift")
            # Each read counter is cumulative within this process, including startup.
            require(len({r["read_bytes"] for r in group}) == 1, "additional repeat reads")
            visits[launch].append((group[0]["http_ns"], median(r["http_ns"] for r in group[1:])))
        pooled[query] = [median(r["http_ns"] for r in trials if bool(r["repeat"]) == repeat)
                         for repeat in (False, True)]
    sums = [fsum(x) / 1e6 for x in zip(*pooled.values(), strict=True)]
    passes = tuple(tuple(fsum(x) / 1e6 for x in zip(*v, strict=True)) for v in visits)
    cold, warm = (summary["http_" + k][arm] for k in ("cold", "warm"))
    reads = sum(r["read_bytes"] for r in queries if not r["repeat"])
    peak = max(r["hwm_bytes"] for r in queries)
    require(reads == cold["read_bytes"] and warm["read_bytes"] == 0 and
            peak == max(cold["peak_worker_bytes"], warm["peak_worker_bytes"]) and
            all(isclose(s, p["sum_query_medians_ms"], rel_tol=0, abs_tol=1e-9)
                for s, p in zip(sums, (cold, warm), strict=True)), "summary mismatch")
    return reads, *sums, peak, passes


def compare(setup, rows, summary):
    fixed = None
    require(setup["runs"] == 5 and setup["cache_mib"] == 6144 and
            setup["query_sha256"].keys() == summary["typed"].keys() and
            not summary["excluded"], "comparison cohort")
    for arm, (name, setting) in ARMS.items():
        require(setup["policies"][arm] == ["adaptive", setting, "all"] and
                setup["settings"][arm]["query"] == {} and
                setup["releases"][arm] == setup["releases"]["adaptive"], "unmatched worker")
        builds = [r["files"] for r in rows if r["arm"] == arm and r["kind"] == "build"]
        require(len(builds) == 2 and builds[0] == builds[1], "unstable image")
        files = builds[0]
        require(set(files) == {"MANIFEST", "dictionary.unified", "spo", "pso", "osp", "pos"}
                and files["MANIFEST"]["bytes"] == 170, "unexpected files")
        others = {k: v for k, v in files.items() if k not in {"MANIFEST", "pos"}}
        if fixed is None:
            fixed = others
        require(fixed == others, "non-POS file changed")
        store = sum(v["bytes"] for v in files.values())
        require(store == summary["builds"][arm]["store_bytes"], "store size")
        yield Point(name, files["pos"]["bytes"], store, *observe(rows, arm, summary))


def panel(fixture):
    setup = json.loads((ROOT / fixture / "setup.json").read_bytes())
    with gzip.open(ROOT / fixture / "samples.jsonl.gz") as src:
        rows = [json.loads(line) for line in src]
    summary = json.loads((ROOT / "summary.json").read_bytes())[fixture]
    return list(compare(setup, rows, summary))


def frontier(points, cost):
    """Compare two coordinates at a time. Keep ties at the same coordinate."""
    return sorted((p for p in points if not any(
        q.store <= p.store and cost(q) <= cost(p) and
        (q.store < p.store or cost(q) < cost(p)) for q in points)), key=lambda p: p.store)


def table():
    for fixture, title in (("watdiv", "WatDiv"), ("bsbm", "BSBM"), ("lubm", "LUBM")):
        filtered, *_, local = panel(fixture)
        yield [title + "-like", *(f"{getattr(filtered, k) / getattr(local, k):.3f}"
                                 for k in ("store", "reads", "first", "repeat", "peak"))]


def series():
    points = panel("bsbm")
    local = points[-1]
    filtered = points[0]
    require(local.store - local.pos == 79_967_509 and
            all(f[0] > base[0] for f, base in zip(filtered.launches, local.launches, strict=True)),
            "fixed components or first-pass comparison")
    yield "Read", [(p, p.reads / 2**20) for p in points]
    for name, column in (("First", "first"), ("Repeat", "repeat")):
        yield name, [(p, getattr(p, column) / getattr(local, column)) for p in points]


def description():
    for (p, reads), (_, first), (_, repeat) in zip(*(values for _, values in series()), strict=True):
        yield [p.name, f"{p.pos / 1e6:.3f}", f"{reads:.2f}", f"{first:.3f}", f"{repeat:.3f}"]


def tex():
    for label, items in series():
        costs = dict(items)
        front = frontier(costs, costs.get)
        for p, y in items:
            print(r"\frontierpoint{" + label + "}{" + p.name + f"}}{{{p.pos / 1e6:.6f}}}{{{y:.7f}}}")
        print(r"\draw[front" + label + "] " +
              " -- ".join(f"({label}{p.name})" for p in front) + ";")
        for p in costs:
            print(r"\node[" + ("on" if p in front else "off") + label + "] at (" +
                  label + p.name + ") {};")


if __name__ == "__main__":
    tex()
