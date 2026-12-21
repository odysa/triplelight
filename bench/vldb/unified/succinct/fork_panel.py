"""Compare full binary relation, implicit levels, an exact depth cut and signed supports."""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile

from build_panel import process, timing
from evidence import DUMPS, RESULTS, require
from forest_score import FIXTURES, COSTS, TIMES
from fork_check import inspect, price, source_pairs
from joint_check import width
from object_score import measure, source
from pair_panel import references, results, run_panel

FIELDS = ("fixture", "mode", "n", "groups", "objects", "depth", "active", "formats",
          "tape_sha256", *COSTS, "sha256", *TIMES, "real_s", "user_s", "sys_s", "rss_bytes")
MODES = ("binary", "branch", "branch-2", "branch-price", "combined")
ARMS = ("binary", "branch", "branch-price", "object", "combined")


def options(mode):
    if mode == "combined":
        return dict(TL_SUCCINCT_AXIS="branch-price", TL_SUCCINCT_FOREST="auto")
    return dict(TL_SUCCINCT_AXIS=mode)


def record(data, builder, driver, output):
    output.mkdir()
    reference = references()
    with (output / "costs.csv").open("x") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(FIELDS)
        for graph in FIXTURES:
            name, n = source(graph, data)
            real = graph in DUMPS
            expected = source_pairs(Path(name[1:])) if real else None
            with tempfile.TemporaryDirectory() as temp:
                folder = Path(temp)
                for mode in (("off", "object", *MODES) if real else MODES):
                    image = folder / mode
                    command = ["/usr/bin/time", *timing(), "/usr/bin/nice", "-n", "16",
                               builder, name, str(n), "1", "build", image]
                    env = dict(LC_ALL="C", TL_SUCCINCT_BUILD="fused", **options(mode))
                    run = subprocess.run(command, env=env, text=True, capture_output=True)
                    require(run.returncode == 0, (run.stdout, run.stderr))
                    meta = dict(t.split("=") for t in run.stdout.splitlines()[1].split()[1:])
                    blob = image.read_bytes()
                    if not real:
                        image.unlink()
                    require(len(blob) == int(meta["image"]), graph)
                    checksum = sha256(blob).hexdigest()
                    if mode not in MODES:
                        require(reference[graph, mode]["sha256"] == checksum, mode)
                        continue
                    shape = inspect(blob, expected)
                    writer.writerow([graph, mode, *shape, *[meta[k] for k in COSTS], checksum,
                                     *[meta[k] for k in TIMES], *process(run.stderr)])
                    fp.flush()
                    del blob
                if real:
                    del expected
                    smoke, _ = measure(builder, name, n, None, "branch-price")
                    (output / f"{graph}-smoke.csv").write_text(smoke)
                    run_panel(driver, graph, data, folder, output, family="fork", variants=ARMS)


def audit(directory):
    reference = references()
    with (RESULTS / "forest-a37.csv").open() as fp:
        signed = {r["fixture"]: r for r in csv.DictReader(fp) if r["mode"] == "auto"}
    with (RESULTS / "bands" / "packets.csv").open() as fp:
        prior = {(r["fixture"], int(r["suffix_width"])): int(r["packets"])
                 for r in csv.DictReader(fp) if r["base"] == "core"}
    with (directory / "costs.csv").open() as fp:
        rows = csv.DictReader(fp)
        require(tuple(rows.fieldnames) == FIELDS, directory)
        for graph in FIXTURES:
            arms = {mode: reference[graph, mode] for mode in ("off", "object")}
            flat = arms["off"]
            n, o = int(flat["n"]), int(flat["objects"])
            full = width(o)
            for mode in MODES:
                row = next(rows)
                require((row["fixture"], row["mode"]) == (graph, mode), row)
                require(all(row[k] == flat[k] for k in ("objects", "n", "groups")), row)
                require(len(bytes.fromhex(row["sha256"])) == len(bytes.fromhex(row["tape_sha256"])) == 32, row)
                require(all(int(row[k]) > 0 for k in (*TIMES, "rss_bytes")), row)
                if mode == "binary":
                    active = list(map(int, row["active"].split("/")))
                    require(active[0] == int(flat["groups"]), graph)
                    if graph in DUMPS:
                        require(active == [prior[graph, rem] for rem in reversed(range(full + 1))], graph)
                prices, formats = price(n, o, active, binary=mode == "binary")
                depth = (full if mode in ("binary", "branch") else
                         2 if mode == "branch-2" else prices.index(min(prices)))
                require(int(row["depth"]) == depth and row["formats"] == formats[:depth], row)
                require(list(map(int, row["active"].split("/"))) == active[:depth + 1], row)
                base = signed[graph] if mode == "combined" else flat
                total = int(base["image"]) + prices[depth] - prices[0]
                require(int(row["replicas"]) == 0, row)
                require(int(row["image"]) == sum(int(row[k]) for k in COSTS[1:]) == total, row)
                if not depth:
                    require(row["sha256"] == base["sha256"], row)
                arms[mode] = row
            require(arms["branch-price"]["tape_sha256"] == arms["combined"]["tape_sha256"], graph)
            print(graph, [(k, int(v["image"]), int(v.get("depth", 0))) for k, v in arms.items()])
            if graph in DUMPS:
                results(directory, graph, arms, family="fork", variants=ARMS, smoke="branch-price")
        require(next(rows, None) is None, "extra receipts")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("data", "output", "builder", "driver"):
        parser.add_argument("--" + flag, type=Path)
    args = parser.parse_args()
    if any(vars(args).values()):
        if not all(vars(args).values()):
            parser.error("replay requires data, output, builder and driver")
        record(args.data, args.builder, args.driver, args.output)
    audit(args.output or RESULTS / "fork-a43")
