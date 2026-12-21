"""Isolate the monotone owner stack from the A50 grant DAG by exact image identity."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import platform
from statistics import median
import subprocess
import tempfile

from cut_panel import TRACE
from evidence import DUMPS, RESULTS, SYNTHETIC, require
from forest_panel import put
from forest_score import COSTS, TIMES
from lane_packets import SYNTHETIC as ROWSETS
from lanes_panel import input_file
from moved_panel import build
from object_score import source
from transport_panel import digest
from vertical_panel import OUT as REF, jobs

OUT = RESULTS / "stack-a57"
GRAPHS = (*DUMPS, *SYNTHETIC, *ROWSETS, "split")
MODES = ("base", "both", "stack")


def policy(graph, mode):
    if graph in SYNTHETIC:
        axis = "closure-planes-0"
        forest = "off"
    else:
        source = next(env for _, label, env, _ in jobs(graph) if label == "planes")
        axis, forest = source["TL_SUCCINCT_AXIS"], source["TL_SUCCINCT_FOREST"]
    return dict(TL_SUCCINCT_CUT=mode if mode != "base" else "both", TL_SUCCINCT_FOREST=forest,
                TL_SUCCINCT_BUILD="fused", TL_SUCCINCT_AXIS="ternary-price" if mode == "base" else axis)


def schedule():
    for step in range(3):
        order = MODES[step:]+MODES[:step]
        yield from order
        yield from reversed(order)


def expected(graph, directory):
    if graph in SYNTHETIC:
        with (RESULTS / "ternary-a47/costs.csv").open() as fp:
            row = next(x for x in csv.DictReader(fp)
                       if x["fixture"] == graph and x["mode"] == "ternary-price")
        return {"base": row["sha256"]}
    out = {}
    with (directory / f"{graph}.jsonl").open() as fp:
        for r in map(json.loads, fp):
            if "build" in r and r["label"] in ("base", "planes"):
                arm = "base" if r["label"] == "base" else "both"
                out[arm] = r["build"]["sha256"]
    require("both" in out, graph)
    return out


def trace(builder, name, n, image, env):
    command = ["/usr/bin/nice", "-n", "16", builder, name, str(n), "1", "build", image]
    config = dict(LC_ALL="C", TL_SUCCINCT_TRACE_CHOICE="1", **env)
    run = subprocess.run(command, text=True, env=config, capture_output=True)
    require(run.returncode == 0, (run.returncode, run.stdout, run.stderr))
    sha = digest(image)
    image.unlink()
    result = {}
    for line in run.stderr.splitlines():
        tag, *fields = line.split()
        require(tag in ("stack", "cut") and tag not in result, line)
        result[tag] = {k: int(v) for k, v in (x.split("=") for x in fields)}
    return dict(sha256=sha, **result)


def record(graph, data, output, builder):
    with tempfile.TemporaryDirectory() as tmp, output.open("x") as fp:
        folder = Path(tmp)
        if graph in ROWSETS:
            path, n = input_file(graph, data, folder)
            name = f"@{path}"
        else:
            name, n = source(graph, data)
        origin = digest(Path(name[1:])) if name.startswith("@") else name
        image = folder / "image"
        put(fp, dict(format="a57", graph=graph, n=n, source=origin, builder=digest(builder),
                     cache="uncontrolled", system=platform.system(), arch=platform.machine()))
        refs = {}
        for mode in MODES:
            receipt = trace(builder, name, n, image, policy(graph, mode))
            refs[mode] = receipt["sha256"]
            put(fp, dict(mode=mode, **receipt))
        require(refs["both"] == refs["stack"], (graph, "primer images"))
        for i, mode in enumerate(schedule()):
            env = policy(graph, mode)
            meta = build(builder, name, n, image, env)
            put(fp, dict(slot=i, mode=mode, env=env, build=meta))
            require(meta["sha256"] == refs[mode], (graph, i, mode))
            image.unlink()
        print(graph, "completed", flush=True)


def audit(graph, output, directory):
    with output.open() as fp:
        header = json.loads(next(fp))
        require(header["graph"] == graph and header["format"] == "a57", header)
        require(header["cache"] == "uncontrolled" and len(bytes.fromhex(header["builder"])) == 32, header)
        n = DUMPS[graph][0] if graph in DUMPS else 10_000_000 if graph == "split" else 1_000_000
        require(header["n"] == n, header)
        if graph in SYNTHETIC:
            require(header["source"] == graph, header)
        else:
            with (directory / f"{graph}.jsonl").open() as f:
                require(header["source"] == json.loads(next(f))["source"], graph)
        refs = expected(graph, directory)
        traces = {}
        for mode in MODES:
            r = json.loads(next(fp))
            require(r["mode"] == mode and len(bytes.fromhex(r["sha256"])) == 32, r)
            require(refs.setdefault(mode, r["sha256"]) == r["sha256"], r)
            counts = r.get("cut", dict.fromkeys(TRACE, 0))
            require(set(counts) == set(TRACE) and min(counts.values()) >= 0, counts)
            require(counts["proofs"] + counts["flows"] <= counts["depths"], counts)
            require(("cut" in r) == (counts["columns"] > 0), r)
            require(("stack" in r) == (mode == "stack" and counts["columns"] > 0), r)
            traces[mode] = counts
        ok = r.get("stack", {}).get("accepted", 0)
        require(ok in (0, 1) and refs["both"] == refs["stack"], refs)
        for k in ("columns", "depths", "selected", "price", "h"):
            require(traces["both"][k] == traces["stack"][k], traces)
        if ok:
            require(all(traces["stack"][k] == 0 for k in ("grants", "events", "flows")), traces)
            require(traces["stack"]["proofs"] > 0, traces)
        else:
            require(traces["stack"] == traces["both"], traces)
        measures = defaultdict(list)
        for i, mode in enumerate(schedule()):
            r = json.loads(next(fp))
            require((r["slot"], r["mode"], r["env"]) == (i, mode, policy(graph, mode)), r)
            b = r["build"]
            require(all(int(b[k]) > 0 for k in (*TIMES, "rss")), b)
            require(int(b["image"]) == sum(int(b[k]) for k in COSTS[1:]), b)
            require(b["sha256"] == refs[mode] and int(b["replicas"]) == 0, b)
            measures[mode].append(b)
        require(next(fp, None) is None, "extra observations")
    print(graph, "accepted", ok, "grants", traces["both"]["grants"],
          {mode: [round(median(int(row[k]) for row in measures[mode])/1e6, 3)
                  for k in ("build_ns", "rss")] for mode in MODES})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("data", "output", "builder"):
        parser.add_argument("--" + key, type=Path)
    parser.add_argument("--reference", type=Path, default=REF)
    parser.add_argument("--graph", choices=GRAPHS)
    args = parser.parse_args()
    if args.output or args.builder:
        if not all((args.output, args.data, args.builder)):
            parser.error("replay requires --data --output --builder")
        args.output.mkdir(exist_ok=True)
    for graph in ([args.graph] if args.graph else GRAPHS):
        path = (args.output or OUT) / f"{graph}.jsonl"
        if args.output:
            record(graph, args.data, path, args.builder)
        audit(graph, path, args.reference)
