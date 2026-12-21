"""Interleave A52 masks and three A53 reverse directions on immutable pilot images."""

import argparse
import json
from pathlib import Path
import platform
import tempfile

from evidence import RESULTS, require
from forest_panel import put
from forest_score import COSTS, TIMES
from lanes_panel import OUT as REFERENCE, check_probes, input_file, plans, probes
from moved_panel import build
from transport_panel import digest

OUT = RESULTS / "lane-meet-a55"
GRAPHS = ("regular", "split")
ARMS = (("local", "off"), ("lanes", "off"), ("lanes", "stream"), ("lanes", "bytes"))


def order():
    return enumerate((*ARMS, *reversed(ARMS)))


def inputs(graph, directory):
    source = directory / f"{graph}.jsonl"
    with source.open() as fp:
        header = json.loads(next(fp))
        require(header["format"] == "a53" and header["graph"] == graph, graph)
        records = list(map(json.loads, fp))
    require(any(r.get("reason") == "accepted" for r in records), source)
    layouts = {r["label"]: r["build"] for r in records if "build" in r}
    packet = directory / f"{graph}.txt"
    require(digest(packet) == header["oracle"], graph)
    return header, packet, layouts


def policies(graph):
    return {label: env for label, env in plans(graph) if label in ("local", "lanes")}


def record(graph, data, directory, output, builder, driver):
    ref, packet, layouts = inputs(graph, directory)
    with tempfile.TemporaryDirectory() as tmp, (output / f"{graph}.jsonl").open("x") as fp:
        folder = Path(tmp)
        path, n = input_file(graph, data, folder)
        require(n == ref["n"] and digest(path) == ref["source"], graph)
        put(fp, dict(graph=graph, format="a55", source=ref["source"], oracle=ref["oracle"],
                     cache="uncontrolled", system=platform.system(), arch=platform.machine(),
                     builder=digest(builder), driver=digest(driver)))
        for label, env in policies(graph).items():
            image = folder / label
            receipt = build(builder, f"@{path}", n, image, env)
            put(fp, dict(label=label, env=env, build=receipt))
            require(receipt["sha256"] == layouts[label]["sha256"], receipt)
        for slot, (label, meet) in order():
            image = folder / label
            sha = digest(image)
            require(sha == layouts[label]["sha256"], label)
            dest = output / f"{graph}-{slot}.csv"
            measured = probes(driver, image, packet, dest, meet=meet)
            put(fp, dict(slot=slot, label=label, meet=meet, image=sha, probes=measured))
            print(graph, slot, label, meet, measured["real_s"], flush=True)


def audit(graph, directory, output):
    ref, file, layouts = inputs(graph, directory)
    packet = [row.split() for row in file.read_text().splitlines()]
    traces = {}
    with (output / f"{graph}.jsonl").open() as fp:
        header = json.loads(next(fp))
        require(header["format"] == "a55" and header["graph"] == graph, header)
        require(header["source"] == ref["source"] and header["oracle"] == ref["oracle"], header)
        require(header["cache"] == "uncontrolled", header)
        require(all(len(bytes.fromhex(header[k])) == 32 for k in ("builder", "driver")), header)
        for label, env in policies(graph).items():
            r = json.loads(next(fp))
            require(r["label"] == label and r["env"] == env, r)
            meta = r["build"]
            require(all(meta[k] == layouts[label][k] for k in (*COSTS, "sha256")), r)
            require(all(int(meta[k]) > 0 for k in (*TIMES, "rss")), r)
        for slot, (label, meet) in order():
            r = json.loads(next(fp))
            require((r["slot"], r["label"], r["meet"]) == (slot, label, meet), r)
            require(r["image"] == layouts[label]["sha256"], r)
            counters = {}
            samples = check_probes(output / f"{graph}-{slot}.csv", packet, r["probes"], signatures=counters)
            key = label, meet
            require(counters == traces.setdefault(key, counters), key)
            print(graph, slot, label, meet, samples["cross-count"], samples["cross-join"])
        require(next(fp, None) is None, "extra records")
    original = traces["lanes", "off"]
    direct = traces["lanes", "stream"]
    require(direct == traces["lanes", "bytes"], "equivalent gate inspections")
    for i, row in enumerate(packet):
        require((row[0] == "cross") == (original[i] != direct[i]), row)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", choices=GRAPHS)
    parser.add_argument("--reference", type=Path, default=REFERENCE)
    for flag in ("data", "builder", "driver", "output"):
        parser.add_argument("--" + flag, type=Path)
    args = parser.parse_args()
    if args.output or args.builder or args.driver:
        if not all((args.output, args.data, args.builder, args.driver)):
            parser.error("replay requires --output --data --builder --driver")
        args.output.mkdir(exist_ok=True)
    for graph in ([args.graph] if args.graph else GRAPHS):
        if args.output:
            record(graph, args.data, args.reference, args.output, args.builder, args.driver)
        audit(graph, args.reference, args.output or OUT)
