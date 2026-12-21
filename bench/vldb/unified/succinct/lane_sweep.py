"""Replay both directions of A54 over byte-identical A53 images with A46 enabled."""

import argparse
import json
from pathlib import Path
import platform
from statistics import median
import tempfile

from evidence import RESULTS, require
from forest_panel import OPTIONS, put
from forest_score import COSTS, TIMES
from lanes_panel import OUT as REFERENCE, input_file, plans, spec
from moved_panel import build
from transport_panel import PROOF, digest, execute

GRAPHS = ("regular", "split")
OUT = RESULTS / "lane-sweep-a54"


def jobs():
    for lane in ("off", "carry", "restore", "both"):
        yield "proof", lane
    for lane in ("off", "both", "both", "off"):
        yield "timed", lane


def reference(graph, directory):
    with (directory / f"{graph}.jsonl").open() as fp:
        header = json.loads(next(fp))
        require(header["format"] == "a53" and header["graph"] == graph, graph)
        records = map(json.loads, fp)
        row = next(row for row in records if row.get("label") == "lanes" and "build" in row)
        case = next(records)
        require(case["reason"] == "accepted" and case["saved"] > 0, case)
        require(row["env"] == dict(plans(graph))["lanes"], row)
        keys = PROOF if graph == "split" else tuple(range(6))
        queries = {i: (spec(graph, i, None), header["proof"][str(i)]) for i in keys}
        return header, row, queries


def record(graph, data, output, directory, builder, sweep):
    header, archived, queries = reference(graph, directory)
    with tempfile.TemporaryDirectory() as tmp, output.open("x") as fp:
        folder = Path(tmp)
        path, n = input_file(graph, data, folder)
        require(n == header["n"] and digest(path) == header["source"], graph)
        image = folder / "image"
        receipt = build(builder, f"@{path}", n, image, archived["env"])
        put(fp, dict(graph=graph, format="a54", source=header["source"], env=archived["env"],
                     builder=digest(builder), sweep=digest(sweep), build=receipt, cache="uncontrolled",
                     system=platform.system(), arch=platform.machine()))
        require(receipt["sha256"] == archived["build"]["sha256"], receipt)
        batch = [q[0] for q in queries.values()]
        for i, (mode, lane) in enumerate(jobs()):
            run = execute(sweep, image, mode, ("all", *OPTIONS), batch, source="transpose",
                          fork="all", lane=lane)
            put(fp, dict(slot=i, mode=mode, lane=lane, **run))
            print(graph, i, mode, lane, round(run["wall_ns"]/1e9, 3), flush=True)
            require(run["exit"] == 0 and not run["stderr"], run)


def audit(graph, output, directory):
    source, archived, queries = reference(graph, directory)
    signatures = {}
    times = {}
    with output.open() as fp:
        header = json.loads(next(fp))
        require(header["graph"] == graph and header["format"] == "a54", graph)
        require(header["source"] == source["source"] and header["cache"] == "uncontrolled", header)
        require(header["env"] == archived["env"], header)
        require(all(len(bytes.fromhex(header[k])) == 32 for k in ("builder", "sweep")), header)
        meta = header["build"]
        require(all(meta[k] == archived["build"][k] for k in (*COSTS, "sha256")), meta)
        require(all(int(meta[k]) > 0 for k in (*TIMES, "rss")), meta)
        for i, (mode, lane) in enumerate(jobs()):
            r = json.loads(next(fp))
            require((r["slot"], r["mode"], r["lane"]) == (i, mode, lane), r)
            require(r["exit"] == 0 and not r["stderr"] and r["rss"] > 0, r)
            require(r["cpu_s"] > 0 and r["wall_ns"] > 0, r)
            for (j, (arg, answer)), row in zip(queries.items(), r["rows"], strict=True):
                require(int(row["slot"]) == j and row["order"] == arg.split(":")[1], row)
                require(int(row["decoded"]) == int(row["rows"]) == answer["rows"], row)
                require(int(row["fold"]) == answer["fold"] and int(row["ns"]) > 0, row)
                require(row["sha256"] == (answer["sha256"] if mode == "proof" else ""), row)
                # Unbound SPO/SOP/PSO/POS use restore. Object-first and
                # predicate-bound POS use carry. Check the two independent
                # toggles by their entire observed work signature.
                carry = int(row["order"]) >= 4 or arg.count(":") == 2
                active = lane in ("both", "carry" if carry else "restore")
                work = tuple(int(row[k]) for k in ("read_bytes", "sorted", "buffered"))
                require(min(work) > 0 and signatures.setdefault((j, active), work) == work, row)
                if mode == "timed":
                    times.setdefault((j, lane), []).append(int(row["ns"]))
        require(next(fp, None) is None, "excess measurements")
    for j in sorted(queries):
        changed = signatures[j, True] != signatures[j, False]
        if queries[j][0].count(":") == 1:
            require(changed, (graph, j, "full sweep bypassed requested route"))
        pair = [round(median(times[j, label])/1e6, 3) for label in ("off", "both")]
        print(graph, j, "changed" if changed else "same", *pair)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("data", "builder", "sweep", "output"):
        parser.add_argument("--" + flag, type=Path)
    parser.add_argument("--reference", type=Path, default=REFERENCE)
    parser.add_argument("--graph", choices=GRAPHS)
    args = parser.parse_args()
    if args.output or args.builder or args.sweep:
        if not all((args.output, args.data, args.builder, args.sweep)):
            parser.error("replay requires --output --data --builder --sweep")
        args.output.mkdir(exist_ok=True)
    for graph in ([args.graph] if args.graph else GRAPHS):
        path = (args.output or OUT) / f"{graph}.jsonl"
        if args.output:
            record(graph, args.data, path, args.reference, args.builder, args.sweep)
        audit(graph, path, args.reference)
