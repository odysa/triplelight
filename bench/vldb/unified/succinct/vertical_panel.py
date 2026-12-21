"""Measure a byte-pinned four-layout rotation and verify A56 against A53's exact symbols."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import platform
from statistics import median
import tempfile

from evidence import RESULTS, require
from forest_panel import OPTIONS, put
from forest_score import COSTS, TIMES
from lanes_panel import GRAPHS, OUT as REFERENCE, check_answers, check_probes, input_file, plans, probes, spec
from moved_panel import build
from transport_panel import PROOF, digest, execute
from vertical_check import compare

OUT = RESULTS / "vertical-a56"
HOT = ("regular", "split")
ORDER = ("base", "local", "lanes", "planes")


def jobs(graph):
    policy = dict(plans(graph))
    old = policy["lanes"]
    policy["planes"] = old | {"TL_SUCCINCT_AXIS": old["TL_SUCCINCT_AXIS"].replace("-lanes-", "-planes-")}
    arms = (*ORDER, *reversed(ORDER)) if graph in HOT else ("lanes", "planes")
    for i, label in enumerate(arms):
        yield i, label, policy[label], "stream" if label == "lanes" else "off"


def reference(directory, graph):
    with (directory / f"{graph}.jsonl").open() as fp:
        header = json.loads(next(fp))
        require(header["format"] == "a53" and header["graph"] == graph, graph)
        originals = {r["label"]: r["build"] for r in map(json.loads, fp) if "build" in r}
        return header, originals


def batch(graph):
    return PROOF if graph == "split" else tuple(range(6))


def modes(slot):
    return ("proof", "timed") if slot < len(ORDER) else ("timed",)


def record(graph, data, directory, output, builder, driver, sweep):
    ref, originals = reference(directory, graph)
    with tempfile.TemporaryDirectory() as tmp, (output / f"{graph}.jsonl").open("x") as fp:
        folder = Path(tmp)
        source, n = input_file(graph, data, folder)
        require(n == ref["n"] and digest(source) == ref["source"], graph)
        put(fp, dict(format="a56", graph=graph, source=ref["source"], cache="uncontrolled",
                     arch=platform.machine(), system=platform.system(), builder=digest(builder),
                     driver=digest(driver), sweep=digest(sweep)))
        packet = directory / f"{graph}.txt"
        if graph in HOT:
            require(digest(packet) == ref["oracle"], graph)
        for i, label, env, meet in jobs(graph):
            image = folder / label
            meta = build(builder, f"@{source}", n, image, env)
            put(fp, dict(slot=i, label=label, env=env, meet=meet, build=meta))
            print(graph, i, label, meta["image"], flush=True)
            if label in originals:
                require(meta["sha256"] == originals[label]["sha256"], meta)
            if label == "planes" and i < len(ORDER):
                prior = folder / "lanes"
                result = compare(prior.read_bytes(), image.read_bytes())
                put(fp, result)
                print(graph, result, flush=True)
                prior.unlink()
            if graph in HOT:
                dest = output / f"{graph}-{i}.csv"
                put(fp, probes(driver, image, packet, dest, meet=meet))
                for mode in modes(i):
                    args = [spec(graph, j, None) for j in batch(graph)]
                    run = execute(sweep, image, mode, ("all", *OPTIONS), args,
                                  source="transpose", fork="all", lane="both")
                    put(fp, dict(slot=i, label=label, mode=mode, **run))
                    print(graph, i, label, mode, round(run["wall_ns"]/1e9, 3), flush=True)
                    require(run["exit"] == 0 and not run["stderr"], run)
            if label != "lanes" or i >= len(ORDER):
                image.unlink()


def verify_build(row, expected):
    meta = row["build"]
    require(all(int(meta[k]) > 0 for k in (*TIMES, "rss")), meta)
    require(len(bytes.fromhex(meta["sha256"])) == 32 and int(meta["replicas"]) == 0, meta)
    require(int(meta["image"]) == sum(int(meta[k]) for k in COSTS[1:]), meta)
    if expected:
        require(all(meta[k] == expected[k] for k in (*COSTS, "sha256")), meta)
    return meta


def verify_scan(graph, row, proof, i, label, mode, signatures):
    require((row["slot"], row["label"], row["mode"]) == (i, label, mode), row)
    require(row["exit"] == 0 and not row["stderr"] and row["rss"] > 0, row)
    require(row["cpu_s"] > 0 and row["wall_ns"] > 0, row)
    total = 0
    for j, t in zip(batch(graph), row["rows"], strict=True):
        expected = proof[j]
        require(int(t["slot"]) == j and t["order"] == spec(graph, j, None).split(":")[1], t)
        require(int(t["decoded"]) == int(t["rows"]) == expected["rows"], t)
        require(int(t["fold"]) == expected["fold"] and int(t["ns"]) > 0, t)
        require(t["sha256"] == (expected["sha256"] if mode == "proof" else ""), t)
        cost = tuple(int(t[k]) for k in ("read_bytes", "sorted", "buffered"))
        # A47 is already in PS row order. Reconstructing it may
        # consume the compressed image without submitting any sort.
        reads, sorted_rows, buffered = cost
        require(reads > 0 and sorted_rows >= 0 and buffered > 0, t)
        if sorted_rows == 0:
            require(label == "base" and t["order"] == "2", t)
        require(signatures.setdefault((label, j), cost) == cost, t)
        total += int(t["ns"])
    return total


def audit(graph, directory, output, data=None):
    ref, originals = reference(directory, graph)
    expected = dict(originals)
    if graph in HOT:
        packet, proof = check_answers(graph, directory, ref, data)
    calls, scans, metrics = {}, {}, defaultdict(lambda: defaultdict(list))
    with (output / f"{graph}.jsonl").open() as fp:
        header = json.loads(next(fp))
        require(header["format"] == "a56" and header["graph"] == graph, header)
        require(header["source"] == ref["source"] and header["cache"] == "uncontrolled", header)
        require(all(len(bytes.fromhex(header[k])) == 32 for k in ("builder", "driver", "sweep")), header)
        for i, label, env, meet in jobs(graph):
            row = json.loads(next(fp))
            require((row["slot"], row["label"], row["env"], row["meet"]) == (i, label, env, meet), row)
            meta = verify_build(row, expected.get(label))
            expected[label] = meta
            if label == "planes" and i < len(ORDER):
                case = json.loads(next(fp))
                require(int(meta["image"]) + case["saved"] == int(originals["lanes"]["image"]), case)
                if case["reason"] == "accepted":
                    require(case["saved"] > 0 and case["g"]*case["d"] == case["recovered"], case)
                    require(len(bytes.fromhex(case["digest"])) == 32, case)
                    require(case["payload"] > 0 and case["directory"] > 0, case)
                else:
                    require(case["reason"] in ("bounds", "no-lanes", "price") and case["saved"] == 0, case)
                    require(meta["sha256"] == originals["lanes"]["sha256"], case)
                print(graph, case)
            if graph not in HOT:
                continue
            scratch = {}
            probes_csv = output / f"{graph}-{i}.csv"
            stats = check_probes(probes_csv, packet, json.loads(next(fp)), signatures=scratch)
            require(scratch == calls.setdefault(label, scratch), label)
            for key, summary in stats.items():
                metrics[label][key].append(summary[0])
            for key in (*TIMES, "rss"):
                metrics[label][key].append(int(meta[key]))
            for mode in modes(i):
                total = verify_scan(graph, json.loads(next(fp)), proof, i, label, mode, scans)
                if mode == "timed":
                    metrics[label]["scan_ns"].append(total)
        require(next(fp, None) is None, "unexpected records")
    for label, fields in metrics.items():
        require(all(len(v) == 2 for v in fields.values()), label)
        print(graph, label, {k: round(median(v)) for k, v in fields.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", choices=GRAPHS)
    parser.add_argument("--reference", type=Path, default=REFERENCE)
    for flag in ("data", "builder", "driver", "sweep", "output"):
        parser.add_argument("--" + flag, type=Path)
    args = parser.parse_args()
    if args.output or args.builder or args.driver or args.sweep:
        if not all((args.output, args.data, args.builder, args.driver, args.sweep)):
            parser.error("replay requires --output --data --builder --driver --sweep")
        args.output.mkdir(exist_ok=True)
    for graph in ([args.graph] if args.graph else GRAPHS):
        if args.output:
            record(graph, args.data, args.reference, args.output, args.builder, args.driver, args.sweep)
        audit(graph, args.reference, args.output or OUT, None if args.output else args.data)
