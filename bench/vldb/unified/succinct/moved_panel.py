"""Verify and meter all-order sweeps with and without direct object columns."""

import argparse
from collections import Counter
import csv
from fractions import Fraction
import json
from operator import itemgetter
from pathlib import Path
import platform
from statistics import median
import struct
import subprocess
import tempfile

from build_panel import process, timing
from evidence import DUMPS, RESULTS, require
from forest_panel import OPTIONS, put
from forest_score import COSTS, TIMES
from fork_scan_panel import answers, fingerprints
from object_score import source
from transport_panel import CASES, DUMP, PROOF, digest, execute, spec

GRAPHS = (*DUMPS, "split")
LAYOUTS = ("hierarchy", "moved")
# A first page on the same SPO tape. The full scalar family could trigger
# m × k independent incidence probes and is intentionally out of scope.
PAGE = 16_384
PAGE_SLOT = 800
SLICE = 7
OUT = RESULTS / "moved-a51"


def known(graph):
    def fetch(file, mode):
        with (RESULTS / file).open() as fp:
            return next(r for r in csv.DictReader(fp) if r["fixture"] == graph and r["mode"] == mode)

    control = fetch("ternary-a47/costs.csv", "ternary-price" if graph == "ontology" else "joint")
    if graph == "split":
        with (RESULTS / "cut-scale-a50.csv").open() as fp:
            moved = next(r for r in csv.DictReader(fp) if r["fixture"] == graph and r["toll"] == "512")
    else:
        moved = fetch("closure-a49/costs.csv", "detach-64" if graph == "ontology" else "joint")
    return dict(zip(LAYOUTS, (control, moved), strict=True))


def extra(graph, path):
    """Independent sorted, low-degree predicate or finite page from original SPO."""
    if graph == "split":
        with path.open("rb") as fp:
            page = list(struct.iter_unpack("<QQQ", fp.read(24 * PAGE)))
        require(len(page) == PAGE and all(a < b for a, b in zip(page, page[1:])), graph)
        n, fold, stamp = fingerprints(page)
        return dict(slot=PAGE_SLOT, arg=f"{PAGE_SLOT}:0/{PAGE}", rows=n, fold=fold, sha256=stamp)
    rows = list(struct.iter_unpack("<QQQ", path.read_bytes()))
    weight = Counter(p for _, p, _ in rows)
    support = Counter(p for _, p in set((s, p) for s, p, _ in rows))
    _, n, p = min((Fraction(t, support[p]), t, p) for p, t in weight.items() if t >= 32)
    emitted = sorted((row for row in rows if row[1] == p), key=itemgetter(2, 0))
    count, fold, stamp = fingerprints(emitted)
    require(n == count, graph)
    return dict(slot=SLICE, arg=f"{SLICE}:3:{p}", rows=n, fold=fold, sha256=stamp,
                predicate=p, subjects=support[p])


def inputs(graph, additional):
    queries = {i: (spec(i, q), result) for i, (q, result) in answers(graph).items()}
    k = PAGE_SLOT if graph == "split" else SLICE
    require(additional["slot"] == k and k not in queries, graph)
    if graph == "split":
        require(additional["rows"] == PAGE and additional["arg"] == f"{k}:0/{PAGE}", additional)
    else:
        require(0 < additional["subjects"] <= additional["rows"] and additional["rows"] >= 32, graph)
        require(additional["arg"] == f'{k}:3:{additional["predicate"]}', graph)
    queries[k] = additional["arg"], additional
    return queries


def jobs(graph):
    if graph == "split":
        full = (*PROOF, PAGE_SLOT)
        scalar = (275, 305, PAGE_SLOT)
        pos = (275,)
    else:
        full = scalar = tuple(range(8))
        pos = (3,)
    for slot, layout in enumerate((*LAYOUTS, *LAYOUTS, *reversed(LAYOUTS))):
        mode = "proof" if slot < 2 else "timed"
        plans = (("all", full), ("carry", pos), ("off", scalar))
        yield slot, layout, mode, plans[::-1] if slot in (1, 3, 5) else plans


def policy(graph, layout):
    axis = "ternary-price"
    if layout == "moved":
        axis = dict(ontology="detach-64", citations="closure-64", split="closure-512")[graph]
    return dict(TL_SUCCINCT_AXIS=axis, TL_SUCCINCT_FOREST="off" if graph == "ontology" else "auto",
                TL_SUCCINCT_BUILD="fused", TL_SUCCINCT_CUT="both")


def build(builder, name, n, image, env):
    cmd = ["/usr/bin/time", *timing(), "/usr/bin/nice", "-n", "16",
           builder, name, str(n), "1", "build", image]
    run = subprocess.run(cmd, text=True, capture_output=True, env=dict(LC_ALL="C", **env))
    require(run.returncode == 0, (run.returncode, run.stdout, run.stderr))
    meta = dict(t.split("=") for t in run.stdout.splitlines()[1].split()[1:])
    require(int(meta["image"]) == image.stat().st_size, image)
    real, user, system, rss = process(run.stderr)
    return {k: meta[k] for k in (*COSTS, *TIMES)} | dict(
        sha256=digest(image), real_s=real, user_s=user, system_s=system, rss=rss)


def record(graph, data, builder, driver, output):
    name, n = source(graph, data)
    other = extra(graph, Path(name[1:]))
    queries = inputs(graph, other)
    references = known(graph)
    with tempfile.TemporaryDirectory() as tmp, output.open("x") as fp:
        put(fp, dict(format="a51", graph=graph, n=n, source=DUMPS.get(graph, (None, DUMP))[1],
                     extra=other, packet=CASES if graph == "split" else "",
                     system=platform.system(), arch=platform.machine(), cache="uncontrolled",
                     builder=digest(builder), driver=digest(driver)))
        image = Path(tmp) / "index"
        for slot, layout, mode, plans in jobs(graph):
            env = policy(graph, layout)
            meta = build(builder, name, n, image, env)
            put(fp, dict(slot=slot, layout=layout, env=env, build=meta))
            require(meta["sha256"] == references[layout]["sha256"], meta)
            for fork, cases in plans:
                args = [queries[i][0] for i in cases]
                result = execute(driver, image, mode, ("all", *OPTIONS), args,
                                 source="transpose", fork=fork)
                put(fp, dict(slot=slot, layout=layout, mode=mode, fork=fork, **result))
                print(graph, slot, layout, mode, fork, round(result["wall_ns"] / 1e9, 3), flush=True)
                require(result["exit"] == 0 and not result["stderr"], result)
            image.unlink()


def audit(graph, file, data=None):
    references = known(graph)
    meters = {}
    times = {}
    with file.open() as fp:
        header = json.loads(next(fp))
        n, stamp = DUMPS.get(graph, (10_000_000, DUMP))
        require(header["format"] == "a51" and header["graph"] == graph and header["n"] == n, header)
        require(header["source"] == stamp and header["cache"] == "uncontrolled", header)
        require(header["packet"] == (CASES if graph == "split" else ""), header)
        require(all(len(bytes.fromhex(header[k])) == 32 for k in ("builder", "driver")), header)
        if data is not None:
            name, _ = source(graph, data)
            require(header["extra"] == extra(graph, Path(name[1:])), graph)
        queries = inputs(graph, header["extra"])
        for slot, layout, mode, plans in jobs(graph):
            entry = json.loads(next(fp))
            require((entry["slot"], entry["layout"]) == (slot, layout), entry)
            require(entry["env"] == policy(graph, layout), entry)
            built = entry["build"]
            require(all(built[k] == references[layout][k] for k in (*COSTS, "sha256")), built)
            require(all(int(built[k]) > 0 for k in (*TIMES, "rss")), built)
            for fork, cases in plans:
                record = json.loads(next(fp))
                require((record["slot"], record["layout"], record["mode"], record["fork"]) ==
                        (slot, layout, mode, fork), record)
                require(record["exit"] == 0 and not record["stderr"] and record["rss"] > 0, record)
                require(record["wall_ns"] > 0 and record["cpu_s"] > 0, record)
                for i, row in zip(cases, record["rows"], strict=True):
                    arg, expected = queries[i]
                    require(int(row["slot"]) == i and row["order"] == arg.split("/")[0].split(":")[1], row)
                    require(int(row["decoded"]) == int(row["rows"]) == expected["rows"], row)
                    require(int(row["fold"]) == expected["fold"] and int(row["ns"]) > 0, row)
                    require(row["sha256"] == (expected["sha256"] if mode == "proof" else ""), row)
                    counts = tuple(int(row[k]) for k in ("read_bytes", "sorted", "buffered"))
                    key = i, layout, fork
                    require(min(counts) >= 0 and counts[0] > 0 and meters.setdefault(key, counts) == counts, row)
                    if fork != "off":
                        require(counts[2] > 0, row)
                    if mode == "timed":
                        times.setdefault(key, []).append(int(row["ns"]))
        require(next(fp, None) is None, "extra records")
    print(graph, header["extra"])
    for i in sorted(queries):
        print(i, {f"{layout}/{fork}": round(median(ns)/1e6, 3)
                  for (slot, layout, fork), ns in times.items() if slot == i})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("output", "data", "builder", "driver"):
        parser.add_argument("--" + option, type=Path)
    parser.add_argument("--graph", choices=GRAPHS)
    args = parser.parse_args()
    if args.output or args.builder or args.driver:
        if not all((args.output, args.data, args.builder, args.driver)):
            parser.error("replay requires --data --builder --driver --output")
        args.output.mkdir(exist_ok=True)
    for graph in ([args.graph] if args.graph else GRAPHS):
        output = (args.output or OUT) / f"{graph}.jsonl"
        if args.output:
            record(graph, args.data, args.builder, args.driver, output)
        audit(graph, output, args.data)
