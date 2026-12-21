"""Verify ordered carry over forked rows and the A43 byte-minimizing prefix."""

import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from operator import itemgetter
from pathlib import Path
import platform
from statistics import median
import struct
import subprocess
import tempfile

from evidence import DUMPS, RESULTS, require
from forest_panel import cases, OPTIONS, put, run_order
from fork_join_panel import images
from fork_panel import options
from object_score import source
from transport_panel import digest, execute, spec

ORACLE = RESULTS / "fork-scan-oracles.csv"
ORDERS = ((0, 1, 2), (0, 2, 1), (1, 0, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0))
PILOT = ("matrix", "rank", "carry", "implicit", "combined")
SPLIT = ("matrix", "carry", "combined")
GRAPHS = (*DUMPS, "split")


def fingerprints(rows):
    fold = 0
    h = sha256()
    mask = (1 << 64) - 1
    for s, p, o in rows:
        for v in (s, p, o):
            fold = ((fold << 7 | fold >> 57) + v) & mask
        h.update(struct.pack("<QQQ", s, p, o))
    return len(rows), fold, h.hexdigest()


def make_oracle(data, path):
    """A direct canonical sort of the two published training input tapes."""
    with path.open("x") as fp:
        out = csv.writer(fp, lineterminator="\n")
        out.writerow(["graph", "slot", "predicate", "rows", "fold", "sha256"])
        for graph in DUMPS:
            name, n = source(graph, data)
            rows = list(struct.iter_unpack("<QQQ", Path(name[1:]).read_bytes()))
            require(len(rows) == n and all(x < y for x, y in zip(rows, rows[1:])), graph)
            for slot, order in enumerate(ORDERS):
                values = sorted(rows, key=itemgetter(*order))
                out.writerow([graph, slot, "", *fingerprints(values)])
            p = Counter(t[1] for t in rows).most_common(1)[0][0]
            values = sorted((t for t in rows if t[1] == p), key=itemgetter(2, 0))
            out.writerow([graph, 6, p, *fingerprints(values)])


def answers(graph):
    if graph == "split":
        return cases()
    with ORACLE.open() as fp:
        records = [r for r in csv.DictReader(fp) if r["graph"] == graph]
    require(len(records) == 7 and records[0]["sha256"] == DUMPS[graph][1], graph)
    result = {}
    for i, r in enumerate(records):
        require(i == int(r["slot"]), r)
        q = {"range": [i, [], 0, None]} if i < 6 else {"scan": [None, int(r["predicate"]), None]}
        result[i] = q, dict(rows=int(r["rows"]), fold=int(r["fold"]), sha256=r["sha256"])
    return result


def layout(graph, arm):
    if arm == "matrix":
        return "off"
    if arm == "combined":
        return "combined"
    if arm == "implicit":
        return "branch"
    return "branch-2" if graph == "ontology" else "branch-price"


def policy(study, arm):
    if study == "a45":
        return "off" if arm == "rank" else "carry"
    return arm if arm in ("carry", "map", "merge") else "all"


def jobs(graph, study):
    split = graph == "split"
    if study == "a45":
        proofs = (305, 315, 285, 320, 275, 361, 447) if split else (3, 4, 5, 6)
        timed = (305, 275, 447) if split else proofs
        arms = SPLIT if split else PILOT
    else:
        proofs = (0, 103, 189, 275, 361, 447, 305) if split else (0, 1, 2, 3, 4, 5, 6)
        timed = (275, 189, 0) if split else (0, 1, 2, 3)
        arms = ("matrix", "carry", "map", "merge", "all", "combined")
        if not split:
            arms += ("implicit",)

    def selected(arm, slots):
        if study == "a46" and (arm == "map" or split and arm == "carry"):
            return (275,) if split else (3,)
        return slots

    for arm in arms:
        yield "proof", 0, 0, arm, selected(arm, proofs)
    for cycle, slot, arm in run_order(arms):
        yield "timed", cycle, slot, arm, selected(arm, timed)


def stamps(graph):
    known = images()
    return {layout(graph, arm): known[graph, layout(graph, arm)]["sha256"]
            for arm in (SPLIT if graph == "split" else PILOT)}


def prepare(graph, data, builder, cache):
    cache.mkdir(exist_ok=True)
    paths = {}
    for axis, expected in stamps(graph).items():
        path = cache / f"{graph}-{axis}.image"
        if not path.exists():
            name, n = source(graph, data)
            env = dict(LC_ALL="C", TL_SUCCINCT_BUILD="fused", **options(axis))
            command = [builder, name, str(n), "1", "build", path]
            subprocess.run(command, env=env, check=True, stdout=subprocess.DEVNULL)
        require(digest(path) == expected, path)
        paths[axis] = path
    return paths


def record(graph, paths, binary, output, study):
    inputs = answers(graph)
    with output.open("x") as fp:
        put(fp, dict(format=f"fork-{study}", graph=graph, arch=platform.machine(),
                     system=platform.system(), cache="uncontrolled",
                     images=stamps(graph), binary=digest(binary)))
        for mode, cycle, slot, arm, selected in jobs(graph, study):
            image = paths[layout(graph, arm)]
            args = [spec(i, inputs[i][0]) for i in selected]
            fork = policy(study, arm)
            result = execute(binary, image, mode, ("all", *OPTIONS), args, fork=fork, source="transpose")
            put(fp, dict(mode=mode, cycle=cycle, slot=slot, arm=arm, **result))
            require(result["exit"] == 0, result)


def audit(graph, path, study):
    inputs = answers(graph)
    meters, times = {}, {}
    with path.open() as fp:
        info = json.loads(next(fp))
        require(info["images"] == stamps(graph) and info["graph"] == graph, info)
        require(info["format"] == f"fork-{study}" and info["cache"] == "uncontrolled", info)
        require(len(bytes.fromhex(info["binary"])) == 32 and info["arch"] and info["system"], info)
        for mode, cycle, slot, arm, selected in jobs(graph, study):
            entry = json.loads(next(fp))
            require((entry["mode"], entry["cycle"], entry["slot"], entry["arm"]) ==
                    (mode, cycle, slot, arm), entry)
            require(entry["exit"] == 0 and not entry["stderr"] and entry["rss"] > 0, entry)
            require(entry["cpu_s"] > 0 and entry["wall_ns"] > 0, entry)
            for i, row in zip(selected, entry["rows"], strict=True):
                query, expected = inputs[i]
                require(int(row["slot"]) == i and int(row["order"]) == int(spec(i, query).split(":")[1]), row)
                require(int(row["rows"]) == int(row["decoded"]) == expected["rows"], row)
                require(int(row["fold"]) == expected["fold"] and int(row["ns"]) > 0, row)
                require(row["sha256"] == (expected["sha256"] if mode == "proof" else ""), row)
                counts = [int(row[k]) for k in ("read_bytes", "sorted", "buffered")]
                require(meters.setdefault((arm, i), counts) == counts, row)
                target = int(row["order"])
                if target in (3, 4, 5) and arm not in ("matrix", "rank"):
                    require(counts[1] >= expected["rows"] and counts[2] > 0, row)
                if target < 3 and arm != "carry":
                    require(counts[2] > 0, row)
                if mode == "timed":
                    times.setdefault(i, {}).setdefault(arm, []).append(int(row["ns"]))
        require(next(fp, None) is None, "extra scan jobs")
        for i, groups in times.items():
            print(graph, i, {arm: round(median(v) / 1e6, 3) for arm, v in groups.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("data", "output", "builder", "driver", "cache"):
        parser.add_argument("--" + flag, type=Path)
    parser.add_argument("--graph", choices=GRAPHS)
    parser.add_argument("--study", choices=("a45", "a46"), default="a45")
    args = parser.parse_args()
    if args.data:
        with tempfile.TemporaryDirectory() as tmp:
            trial = Path(tmp) / "oracle.csv"
            make_oracle(args.data, trial)
            require(trial.read_bytes() == ORACLE.read_bytes(), "pilot reference mismatch")
    if any((args.builder, args.driver, args.output, args.cache)):
        if not all((args.data, args.builder, args.driver, args.output, args.cache)):
            parser.error("use --data, --builder, --driver, --cache and --output together")
        args.output.mkdir(exist_ok=True)
    for name in ([args.graph] if args.graph else GRAPHS):
        file = (args.output or RESULTS / f"fork-scan-{args.study}") / f"{name}.jsonl"
        if args.output:
            record(name, prepare(name, args.data, args.builder, args.cache), args.driver, file, args.study)
        audit(name, file, args.study)
