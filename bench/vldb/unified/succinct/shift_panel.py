"""Test A58 on fixed-degree swaps and the two real training controls."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import platform
from statistics import median
import tempfile

from evidence import DUMPS, RESULTS, require
from forest_panel import OPTIONS, put
from lane_packets import oracle, ordered, patterns
from lanes_panel import check_probes, input_file, probes
from moved_panel import build
from shift_check import compare
from shift_packets import DOSES, RUNS, generate
from transport_panel import digest, execute
from vertical_panel import OUT as CONTROL, verify_build, verify_scan

OUT = RESULTS / "shift-a58"
GRAPHS = (*DUMPS, *RUNS)


def jobs(graph):
    real = graph in DUMPS
    arms = ("planes", "shift") if real else ("planes", "shift", "shift", "planes")
    for i, label in enumerate(arms):
        mode = "detach" if real else "closure"
        env = dict(TL_SUCCINCT_AXIS=f"{mode}-{label}-64", TL_SUCCINCT_BUILD="fused",
                   TL_SUCCINCT_FOREST="off" if real else "auto", TL_SUCCINCT_CUT="both")
        yield i, label, env


def source(graph, folder, data, generator=generate):
    if graph in DUMPS:
        path, n = input_file(graph, data, folder)
        return path, n, {}
    path = folder/"rows"
    return path, 1_000_000, generator(graph, path)


def modes(i):
    return ("proof", "timed") if i < 2 else ("timed",)


def record(graph, data, output, builder, driver, sweep, *, generator=generate):
    with tempfile.TemporaryDirectory() as tmp, (output/f"{graph}.jsonl").open("x") as fp:
        folder = Path(tmp)
        path, n, edit = source(graph, folder, data, generator)
        info = dict(graph=graph, format="a58", edit=edit, n=n, source=digest(path),
                    cache="uncontrolled", arch=platform.machine(), system=platform.system(),
                    builder=digest(builder), driver=digest(driver), sweep=digest(sweep))
        packet = output/f"{graph}.txt"
        if graph in RUNS:
            with packet.open("x") as queries:
                queries.write(oracle(graph, path))
            info.update(proof=ordered(graph, path), oracle=digest(packet))
        put(fp, info)
        for i, label, env in jobs(graph):
            image = folder/f"image{i}"
            meta = build(builder, f"@{path}", n, image, env)
            put(fp, dict(slot=i, label=label, env=env, build=meta))
            print(graph, i, label, meta["image"], flush=True)
            if i == 1:
                prior = folder/"image0"
                comparison = compare(prior.read_bytes(), image.read_bytes())
                put(fp, comparison)
                prior.unlink()
            if graph in RUNS:
                dest = output/f"{graph}-{i}.csv"
                put(fp, probes(driver, image, packet, dest))
                for mode in modes(i):
                    args = [f"{j}:{j}" for j in range(6)]
                    result = execute(sweep, image, mode, ("all", *OPTIONS), args,
                                     source="transpose", fork="all", lane="both")
                    put(fp, dict(slot=i, label=label, mode=mode, **result))
                    require(result["exit"] == 0 and not result["stderr"], result)
            if i:
                image.unlink()


def prior(graph):
    if graph not in DUMPS and graph != RUNS[0]:
        return None
    name = graph if graph in DUMPS else "regular"
    with (CONTROL/f"{name}.jsonl").open() as fp:
        return next(row["build"] for row in map(json.loads, fp) if row.get("label") == "planes")


def check_packet(graph, output, header, replay, *, generator=generate):
    if graph in DUMPS:
        require((header["n"], header["source"]) == DUMPS[graph] and not header["edit"], graph)
        return None, None
    dose = DOSES[RUNS.index(graph)]
    edit = header["edit"]
    require(edit["exchanges"] == dose and edit["affected"] == 2*dose and edit["defects"] == 4*dose,
            edit)
    require(edit["predicted"] == (max(0, 92024-32*dose) if dose else 0), edit)
    packet = output/f"{graph}.txt"
    require(digest(packet) == header["oracle"], graph)
    rows = [r.split() for r in packet.read_text().splitlines()]
    for row, (family, op, order, left, right) in zip(rows, patterns(graph), strict=True):
        require(row[:7] == list(map(str, (family, op, order, *left, *right))), row)
    proof = {int(slot): info for slot, info in header["proof"].items()}
    require(header["source"] == proof[0]["sha256"] and set(proof) == set(range(6)), graph)
    require(all(answer["rows"] == header["n"] == 1_000_000 for answer in proof.values()), graph)
    if replay:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"replay"
            require(generator(graph, path) == edit and digest(path) == header["source"], graph)
            require(oracle(graph, path) == packet.read_text(), graph)
            require(ordered(graph, path) == proof, graph)
    return rows, proof


def audit(graph, output, replay=False, *, generator=generate):
    metrics = defaultdict(lambda: defaultdict(list))
    refs = {"planes": prior(graph)}
    tables, signatures = {}, {}
    with (output/f"{graph}.jsonl").open() as fp:
        header = json.loads(next(fp))
        require(header["graph"] == graph and header["format"] == "a58", graph)
        require(header["cache"] == "uncontrolled" and
                all(len(bytes.fromhex(header[k])) == 32 for k in ("builder", "driver", "sweep")), graph)
        packet, proof = check_packet(graph, output, header, replay, generator=generator)
        for i, label, env in jobs(graph):
            row = json.loads(next(fp))
            require((row["slot"], row["label"], row["env"]) == (i, label, env), row)
            meta = verify_build(row, refs.get(label))
            refs[label] = meta
            if i == 1:
                change = json.loads(next(fp))
                saved = int(refs["planes"]["image"])-int(meta["image"])
                require(0 <= saved == change["saved"], change)
                if saved:
                    require(change["reason"] == "accepted" and change["before"]-change["cost"] == saved,
                            change)
                    require(change["recovered"] == change["t"] and
                            len(bytes.fromhex(change["digest"])) == 32, change)
                else:
                    require(meta["sha256"] == refs["planes"]["sha256"], meta)
                if graph in RUNS:
                    require(header["edit"]["predicted"] == saved, change)
                    if graph != RUNS[0]:
                        require(change["edits"] == header["edit"]["defects"], change)
                print(graph, change, flush=True)
            if graph in DUMPS:
                continue
            fields = metrics[label]
            fields["build"].append(int(meta["build_ns"]))
            fields["rss"].append(int(meta["rss"]))
            costs = {}
            calls = check_probes(output/f"{graph}-{i}.csv", packet, json.loads(next(fp)), signatures=costs)
            require(costs == tables.setdefault(label, costs), graph)
            for key, (p50, _, _) in calls.items():
                fields[key].append(p50)
            for mode in modes(i):
                elapsed = verify_scan(graph, json.loads(next(fp)), proof, i, label, mode, signatures)
                if mode == "timed":
                    fields["scan"].append(elapsed)
        require(next(fp, None) is None, graph)
    for label, fields in metrics.items():
        require(all(len(values) == 2 for values in fields.values()), graph)
        print(graph, label, {k: round(median(values)) for k, values in fields.items()}, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "output", "builder", "driver", "sweep"):
        parser.add_argument("--"+name, type=Path)
    parser.add_argument("--graph", choices=GRAPHS)
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    if args.output or args.builder or args.driver or args.sweep:
        if not all((args.output, args.data, args.builder, args.driver, args.sweep)):
            parser.error("recording needs --output --data --builder --driver --sweep")
        args.output.mkdir(exist_ok=True)
    for graph in ([args.graph] if args.graph else GRAPHS):
        if args.output:
            record(graph, args.data, args.output, args.builder, args.driver, args.sweep)
        audit(graph, args.output or OUT, args.replay)
