"""Compare paid PS masks, projection-only controls and the storage guard."""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile

from build_panel import process, timing
from closure_check import check, FIELDS as SHAPE
from evidence import DUMPS, RESULTS, require
from forest_score import COSTS, TIMES
from fork_check import source_pairs
from fork_join_panel import images
from object_score import measure, source
from pair_panel import results, run_panel

FIELDS = ("fixture", "mode", *SHAPE, *COSTS, "sha256", *TIMES, "real_s", "user_s", "sys_s", "rss_bytes")
MODES = ("ternary-price", "detach-0", "detach-64", "detach-512", "closure", "closure-64", "closure-512", "joint")
ARMS = ("ternary-price", "detach-64", "detach-0", "detach-64", "detach-512")


def record(data, builder, driver, output):
    output.mkdir()
    reference = images()
    with (output / "costs.csv").open("x") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(FIELDS)
        for graph in DUMPS:
            name, n = source(graph, data)
            expected = source_pairs(Path(name[1:]))
            with tempfile.TemporaryDirectory() as temp:
                folder = Path(temp)
                for mode in ("off", *MODES):
                    image = folder / mode
                    command = ["/usr/bin/time", *timing(), "/usr/bin/nice", "-n", "16",
                               builder, name, str(n), "1", "build", image]
                    env = dict(LC_ALL="C", TL_SUCCINCT_BUILD="fused", TL_SUCCINCT_AXIS=mode)
                    if mode == "joint":
                        env.update(TL_SUCCINCT_FOREST="auto", TL_SUCCINCT_AXIS="closure-64")
                    run = subprocess.run(command, env=env, text=True, capture_output=True)
                    require(run.returncode == 0, (run.stdout, run.stderr))
                    meta = dict(t.split("=") for t in run.stdout.splitlines()[1].split()[1:])
                    blob = image.read_bytes()
                    checksum = sha256(blob).hexdigest()
                    require(len(blob) == int(meta["image"]), graph)
                    if mode == "off":
                        require(reference[graph, mode]["sha256"] == checksum, mode)
                        continue
                    shape = check(blob, expected)
                    writer.writerow([graph, mode, *shape, *[meta[k] for k in COSTS], checksum,
                                     *[meta[k] for k in TIMES], *process(run.stderr)])
                    fp.flush()
                    del blob
                del expected
                run_panel(driver, graph, data, folder, output, family="closure", variants=ARMS)
                smoke, _ = measure(builder, name, n, None, "closure-64")
                (output / f"{graph}-smoke.csv").write_text(smoke)


def audit(directory):
    reference = images()
    with (RESULTS / "ternary-a47" / "costs.csv").open() as fp:
        prices = {(r["fixture"], r["mode"]): r for r in csv.DictReader(fp)}
    with (directory / "costs.csv").open() as fp:
        rows = csv.DictReader(fp)
        require(tuple(rows.fieldnames) == FIELDS, directory)
        for graph, (n, _) in DUMPS.items():
            arms = {"off": reference[graph, "off"]}
            for mode in MODES:
                row = next(rows)
                require((row["fixture"], row["mode"]) == (graph, mode), row)
                require(int(row["n"]) == int(row["proof_pairs"]) == n, row)
                require(all(row[k] == arms["off"][k] for k in ("groups", "objects")), row)
                require(len(bytes.fromhex(row["sha256"])) == 32, row)
                require(all(int(row[k]) > 0 for k in (*TIMES, "rss_bytes")), row)
                require(int(row["image"]) == sum(int(row[k]) for k in COSTS[1:]), row)
                require(int(row["replicas"]) == 0, row)
                selected = int(row["selected"])
                require(selected <= int(row["objects"]), row)
                require(0 <= int(row["non_top_k"]) <= selected, row)
                require(0 <= int(row["sparse"]) <= selected <= int(row["moved"]) <= n, row)
                require(len(bytes.fromhex(row["mask_sha256"])) == (32 if selected else 0), row)
                if mode == "ternary-price":
                    require(row["sha256"] == prices[graph, mode]["sha256"], row)
                if mode.startswith("closure"):
                    toll = 0 if mode == "closure" else int(mode.split("-")[1])
                    base = arms["ternary-price"]
                    proposal = arms[f"detach-{toll}"]
                    charge = int(proposal["image"]) + toll * int(proposal["selected"])
                    chosen = proposal if charge < int(base["image"]) else base
                    require(row["sha256"] == chosen["sha256"], row)
                if mode == "joint":
                    full = prices[graph, mode]
                    delta = int(arms["closure-64"]["image"]) - int(arms["ternary-price"]["image"])
                    require(int(row["image"]) == int(full["image"]) + delta, row)
                arms[mode] = row
            print(graph, [(k, int(v["image"]), int(v.get("selected", 0))) for k, v in arms.items()])
            results(directory, graph, arms, family="closure", variants=ARMS, smoke="closure-64")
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
    audit(args.output or RESULTS / "closure-a49")
