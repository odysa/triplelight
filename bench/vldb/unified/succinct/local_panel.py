"""Verify conditional PS ranks and measure their effect on the A49 choices."""

import argparse
import csv
import json
from pathlib import Path
import platform
import tempfile

from closure_check import check, FIELDS
from evidence import DUMPS, RESULTS, SYNTHETIC, require
from forest_panel import OPTIONS, put
from forest_score import COSTS, TIMES
from fork_check import source_pairs
from moved_panel import build, extra, inputs, jobs, known, policy
from object_score import measure, source
from pair_panel import run_panel, results
from transport_panel import digest, execute

GRAPHS = (*DUMPS, *SYNTHETIC, "split")
ARMS = ("ternary-price", "detach-0", "detach-local-0", "detach-64", "detach-local-64")
OUT = RESULTS / "local-a52"
META = ("kind", "dimension", "directory", "saved")


def plans(graph):
    if graph in DUMPS:
        for axis in ("off", *ARMS, "closure-local-64"):
            yield axis, dict(TL_SUCCINCT_BUILD="fused", TL_SUCCINCT_AXIS=axis,
                             TL_SUCCINCT_CUT="both", TL_SUCCINCT_FOREST="off")
    if graph in SYNTHETIC:
        for axis in ("closure-0", "closure-local-0"):
            yield axis, dict(TL_SUCCINCT_BUILD="fused", TL_SUCCINCT_AXIS=axis,
                             TL_SUCCINCT_CUT="both", TL_SUCCINCT_FOREST="off")
    else:
        for layout in ("moved", "local"):
            env = policy(graph, "moved")
            if layout == "local":
                env["TL_SUCCINCT_AXIS"] = env["TL_SUCCINCT_AXIS"].replace("-", "-local-")
            yield layout, env


def references(graph):
    def table(file):
        with (RESULTS / file).open() as fp:
            return [r for r in csv.DictReader(fp) if r["fixture"] == graph]

    if graph in SYNTHETIC:
        return {"closure-0": next(r for r in table("cut-a50.csv") if r["mode"] == "both")}
    refs = {"moved": known(graph)["moved"]}
    if graph in DUMPS:
        refs.update({r["mode"]: r for r in table("closure-a49/costs.csv")})
        refs["off"] = next(r for r in table("object-a41/costs.csv") if r["mode"] == "off")
    return refs


def sweep_campaign(graph):
    for i, arm, mode, schedule in jobs(graph):
        layout = "moved" if arm == "hierarchy" else "local"
        for fork, cases in schedule:
            if fork != "carry" and (mode == "proof" or fork == "all"):
                yield i, layout, mode, fork, cases


def record(graph, data, builder, driver, sweep, output):
    name, n = source(graph, data)
    expected = source_pairs(Path(name[1:])) if graph in DUMPS else None
    manifest = dict(format="a52", graph=graph, builder=digest(builder), n=n,
                    arch=platform.machine(), system=platform.system(), cache="uncontrolled")
    if graph not in SYNTHETIC:
        manifest.update(driver=digest(driver), sweep=digest(sweep), extra=extra(graph, Path(name[1:])))
    file = output / f"{graph}.jsonl"
    with tempfile.TemporaryDirectory() as tmp, file.open("x") as fp:
        folder = Path(tmp)
        put(fp, manifest)
        for layout, env in plans(graph):
            image = folder / layout
            meta = build(builder, name, n, image, env)
            info = {}
            shape = dict(zip(FIELDS, check(image.read_bytes(), expected, metadata=info), strict=True))
            put(fp, dict(layout=layout, env=env, build=meta, shape=shape, support=info))
            print(graph, layout, meta["image"], info, flush=True)
            if graph in SYNTHETIC:
                image.unlink()
        del expected
        if graph in DUMPS:
            run_panel(driver, graph, data, folder, output, family="local", variants=ARMS)
            smoke, _ = measure(builder, name, n, None, "closure-local-64")
            (output / f"{graph}-smoke.csv").write_text(smoke)
        if graph not in SYNTHETIC:
            queries = inputs(graph, manifest["extra"])
            for i, layout, mode, fork, cases in sweep_campaign(graph):
                args = [queries[j][0] for j in cases]
                result = execute(sweep, folder / layout, mode, ("all", *OPTIONS), args,
                                 fork=fork, source="transpose")
                put(fp, dict(slot=i, layout=layout, mode=mode, fork=fork, **result))
                print(graph, i, layout, mode, fork, result["exit"], flush=True)
                require(result["exit"] == 0 and not result["stderr"], result)


def validate(graph, entries):
    refs = references(graph)
    models = {}
    shapes = {}
    for layout, env in plans(graph):
        row = json.loads(next(entries))
        require(row["layout"] == layout and row["env"] == env, row)
        meta, shape, info = row["build"], row["shape"], row["support"]
        require(set(shape) == set(FIELDS), row)
        require(shape["n"] == int(next(iter(refs.values()))["n"]), row)
        require(shape["proof_pairs"] == (shape["n"] if graph in DUMPS else 0), row)
        require(len(bytes.fromhex(meta["sha256"])) == 32 and int(meta["replicas"]) == 0, row)
        require(int(meta["image"]) == sum(int(meta[k]) for k in COSTS[1:]), row)
        require(all(int(meta[k]) > 0 for k in (*TIMES, "rss")), row)
        if layout in refs:
            require(all(meta[k] == refs[layout][k] for k in (*COSTS, "sha256")), row)
        if info:
            require(set(info) == set(META) and shape["selected"] > 0, row)
            kind, d, head, saving = (info[k] for k in META)
            require(kind in (0, 1, 2, 3), row)
            require(shape["groups"] - shape["live"] <= d <= shape["groups"], row)
            require((kind == 0 and saving == head == 0) or
                    (kind > 0 and saving > 0 and d <= shape["moved"]), row)
            require(kind != 1 or d == shape["groups"] - shape["live"], row)
            require(kind not in (1, 2) or head == 8*(kind-1), row)
        else:
            require(shape["selected"] == 0, row)
        if layout == "local" or "-local-" in layout:
            prior = "moved" if layout == "local" else layout.replace("-local-", "-")
            ref = models.get(prior, refs.get(prior))
            require(ref is not None and int(meta["image"]) <= int(ref["image"]), row)
            if prior in shapes and shapes[prior]["selected"] == shape["selected"]:
                require(all(shapes[prior][k] == shape[k] for k in
                            ("groups", "objects", "live", "live_bytes", "depth", "moved")), row)
                require(int(ref["image"]) - int(meta["image"]) == info.get("saved", 0), row)
            if int(meta["image"]) == int(ref["image"]):
                require(meta["sha256"] == ref["sha256"], row)
            print(graph, layout, meta["image"], shape["selected"], info)
        models[layout] = meta
        shapes[layout] = shape
    return models


def audit(graph, output, data=None):
    with (output / f"{graph}.jsonl").open() as fp:
        header = json.loads(next(fp))
        require(header["graph"] == graph and header["format"] == "a52", header)
        require(header["cache"] == "uncontrolled" and len(bytes.fromhex(header["builder"])) == 32, header)
        models = validate(graph, fp)
        if graph in DUMPS:
            results(output, graph, models, family="local", variants=ARMS, smoke="closure-local-64")
        if graph not in SYNTHETIC:
            require(all(len(bytes.fromhex(header[k])) == 32 for k in ("driver", "sweep")), header)
            if data:
                name, _ = source(graph, data)
                require(header["extra"] == extra(graph, Path(name[1:])), graph)
            queries = inputs(graph, header["extra"])
            meters = {}
            for i, layout, mode, fork, cases in sweep_campaign(graph):
                record = json.loads(next(fp))
                require((record["slot"], record["layout"], record["mode"], record["fork"]) ==
                        (i, layout, mode, fork), record)
                require(record["exit"] == 0 and not record["stderr"] and record["rss"] > 0, record)
                require(record["cpu_s"] > 0 and record["wall_ns"] > 0, record)
                for j, row in zip(cases, record["rows"], strict=True):
                    arg, answer = queries[j]
                    require(int(row["slot"]) == j and row["order"] == arg.split("/")[0].split(":")[1], row)
                    require(int(row["rows"]) == int(row["decoded"]) == answer["rows"], row)
                    require(int(row["fold"]) == answer["fold"] and int(row["ns"]) > 0, row)
                    require(row["sha256"] == (answer["sha256"] if mode == "proof" else ""), row)
                    cost = tuple(int(row[k]) for k in ("read_bytes", "sorted", "buffered"))
                    require(cost[0] > 0 and (fork == "off" or cost[2] > 0), row)
                    require(meters.setdefault((layout, fork, j), cost) == cost, row)
        require(next(fp, None) is None, "extra records")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("output", "data", "builder", "driver", "sweep"):
        parser.add_argument("--" + field, type=Path)
    parser.add_argument("--graph", choices=GRAPHS)
    args = parser.parse_args()
    if args.output or args.builder or args.driver or args.sweep:
        if not all((args.output, args.data, args.builder, args.driver, args.sweep)):
            parser.error("replay requires --output --data --builder --driver --sweep")
        args.output.mkdir(exist_ok=True)
    for graph in ([args.graph] if args.graph else GRAPHS):
        if args.output:
            record(graph, args.data, args.builder, args.driver, args.sweep, args.output)
        audit(graph, args.output or OUT, args.data)
