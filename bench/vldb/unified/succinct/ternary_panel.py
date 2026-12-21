"""Price each mixed projection from its three outcomes, then audit ordered answers."""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile

from band_score import words
from build_panel import process, timing
from evidence import DUMPS, RESULTS, require
from forest_score import FIXTURES, COSTS, TIMES
from fork_check import inspect, source_pairs
from fork_join_panel import images
from joint_check import width
from object_score import measure, source
from pair_panel import results, run_panel

FIELDS = ("fixture", "mode", "n", "groups", "objects", "depth", "active", "formats",
          "tape_sha256", "rights", *COSTS, "sha256", *TIMES, "real_s", "user_s", "sys_s", "rss_bytes")
MODES = ("ternary", "fixed", "ternary-price", "joint")
ARMS = ("prior", "prior", "fixed", "ternary-price", "ternary-price")


def controls(reference, graph):
    # The price-only ontology depth is zero. Use A43's forced h=2
    # instead, allowing a same-depth representation comparison.
    old = reference[graph, "branch-price"]
    return old if int(old["depth"]) else reference[graph, "branch-2"]


def options(mode, prior):
    if mode == "fixed":
        return dict(TL_SUCCINCT_AXIS="ternary-" + prior["depth"])
    if mode == "joint":
        return dict(TL_SUCCINCT_AXIS="ternary-price", TL_SUCCINCT_FOREST="auto")
    return dict(TL_SUCCINCT_AXIS=prior["mode"] if mode == "prior" else mode)


def record(data, builder, driver, output):
    output.mkdir()
    reference = images()
    with (output / "costs.csv").open("x") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(FIELDS)
        for graph in FIXTURES:
            name, n = source(graph, data)
            prior = controls(reference, graph)
            real = graph in DUMPS
            expected = source_pairs(Path(name[1:])) if real else None
            with tempfile.TemporaryDirectory() as temp:
                folder = Path(temp)
                for mode in (("off", "prior", *MODES) if real else MODES):
                    image = folder / mode
                    command = ["/usr/bin/time", *timing(), "/usr/bin/nice", "-n", "16",
                               builder, name, str(n), "1", "build", image]
                    env = dict(LC_ALL="C", TL_SUCCINCT_BUILD="fused", **options(mode, prior))
                    run = subprocess.run(command, env=env, text=True, capture_output=True)
                    require(run.returncode == 0, (run.stdout, run.stderr))
                    meta = dict(t.split("=") for t in run.stdout.splitlines()[1].split()[1:])
                    blob = image.read_bytes()
                    if not real:
                        image.unlink()
                    require(len(blob) == int(meta["image"]), graph)
                    checksum = sha256(blob).hexdigest()
                    if mode not in MODES:
                        base = prior if mode == "prior" else reference[graph, mode]
                        require(base["sha256"] == checksum, mode)
                        continue
                    shape = inspect(blob, expected, profile=True)
                    writer.writerow([graph, mode, *shape, *[meta[k] for k in COSTS], checksum,
                                     *[meta[k] for k in TIMES], *process(run.stderr)])
                    fp.flush()
                    del blob
                if real:
                    del expected
                    smoke, _ = measure(builder, name, n, None, "ternary-price")
                    (output / f"{graph}-smoke.csv").write_text(smoke)
                    run_panel(driver, graph, data, folder, output, family="ternary", variants=ARMS)


def price(active, rights):
    depth = len(rights)
    require(len(active) == depth+1, "incomplete outcomes")
    edge_plane = 8 * words(active[-1])
    prices = [(depth + 1) * edge_plane]
    formats = []
    prefix = 16
    for i, r in enumerate(rights):
        n, live = active[i:i+2]
        l, f = live - r, live - n
        require(0 <= l <= n and 0 <= r <= n and 0 <= f <= min(l, r), "bad projected count")
        symbols = [n - r, n - l, f]
        if f == n:
            tag, planes = 0, 0
        elif f == 0:
            tag, planes = 1, words(n)
        elif l == n or r == n:
            tag, planes = (6 if l == n else 7), words(n)
        else:
            tag = 3 + symbols.index(max(symbols))
            exceptions = n - max(symbols)
            planes = words(n) + words(exceptions)
            if planes == 2 * words(n):
                tag = 2
        formats.append(str(tag))
        prefix += 8 * (1 + planes)
        prices.append(prefix + (edge_plane * (depth - i) if i + 1 < depth else 0))
    return prices, "".join(formats)


def audit(directory):
    reference = images()
    with (RESULTS / "forest-a37.csv").open() as fp:
        signed = {r["fixture"]: r for r in csv.DictReader(fp) if r["mode"] == "auto"}
    with (directory / "costs.csv").open() as fp:
        rows = csv.DictReader(fp)
        require(tuple(rows.fieldnames) == FIELDS, directory)
        for graph in FIXTURES:
            prior = controls(reference, graph)
            flat = reference[graph, "off"]
            arms = dict(off=flat, prior=prior)
            for mode in MODES:
                row = next(rows)
                require((row["fixture"], row["mode"]) == (graph, mode), row)
                require(all(row[k] == flat[k] for k in ("objects", "n", "groups")), row)
                require(len(bytes.fromhex(row["sha256"])) == len(bytes.fromhex(row["tape_sha256"])) == 32, row)
                require(all(int(row[k]) > 0 for k in (*TIMES, "rss_bytes")), row)
                if mode == "ternary":
                    d = width(int(row["objects"]))
                    require(row["active"] == reference[graph, "branch"]["active"], row)
                    active, rights = [list(map(int, row[k].split("/"))) for k in ("active", "rights")]
                    require(len(rights) == d, row)
                    prices, formats = price(active, rights)
                depth = d if mode == "ternary" else (
                    int(prior["depth"]) if mode == "fixed" else prices.index(min(prices)))
                require(int(row["depth"]) == depth and row["formats"] == formats[:depth], row)
                require(row["active"] == "/".join(map(str, active[:depth+1])), row)
                require(row["rights"] == "/".join(map(str, rights[:depth])), row)
                base = signed[graph] if mode == "joint" else flat
                total = int(base["image"]) + prices[depth] - prices[0]
                require(int(row["replicas"]) == 0, row)
                require(int(row["image"]) == sum(int(row[k]) for k in COSTS[1:]) == total, row)
                if not depth:
                    require(row["sha256"] == base["sha256"], row)
                arms[mode] = row
            best = arms["ternary-price"]
            require(int(best["image"]) <= int(reference[graph, "branch-price"]["image"]), best)
            require(best["tape_sha256"] == arms["joint"]["tape_sha256"], graph)
            print(graph, [(k, int(v["image"]), int(v.get("depth", 0))) for k, v in arms.items()])
            if graph in DUMPS:
                results(directory, graph, arms, family="ternary", variants=ARMS, smoke="ternary-price")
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
    audit(args.output or RESULTS / "ternary-a47")
