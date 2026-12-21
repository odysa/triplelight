"""Compare whole-level scatter with trie differences on bit-identical training images."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import platform
from statistics import median
import subprocess
import tempfile

from build_panel import process, timing
from evidence import RESULTS, require
from forest_panel import cases, OPTIONS, put
from forest_score import COSTS, FIXTURES, TIMES
from fork_join_panel import images
from fork_panel import options
from object_score import source
from transport_panel import CASES, PROOF, digest, execute, spec

FIELDS = ("fixture", "axis", "slot", "builder", "n", *COSTS, "sha256",
          *TIMES, "real_s", "user_s", "sys_s", "rss_bytes")


def references():
    known = images()
    with (RESULTS / "ternary-a47" / "costs.csv").open() as fp:
        for row in csv.DictReader(fp):
            known[row["fixture"], row["mode"]] = row
    return known


def jobs(graph):
    modes = ("branch-price", "joint")
    if graph != "split":
        modes += ("ternary-price", "ternary")
    for i, axis in enumerate(modes):
        turns = ("stable", "paths", "paths", "stable")
        if i % 2:
            turns = ("paths", "stable", "stable", "paths")
        for slot, arm in enumerate(turns):
            yield axis, slot, arm


def prove(driver, image, output, expected):
    items = cases()
    args = [spec(i, items[i][0]) for i in PROOF]
    result = execute(driver, image, "proof", ("all", *OPTIONS), args, fork="all", source="transpose")
    with output.open("x") as fp:
        put(fp, dict(cases=CASES, binary=digest(driver), image=expected,
                     arch=platform.machine(), system=platform.system(), **result))
    require(result["exit"] == 0 and not result["stderr"], result)


def record(data, builder, driver, output):
    known = references()
    output.mkdir()
    with tempfile.TemporaryDirectory() as temp, (output / "builds.csv").open("x") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(FIELDS)
        for graph in FIXTURES:
            name, n = source(graph, data)
            image = Path(temp) / "index"
            for axis, slot, arm in jobs(graph):
                env = options(axis)
                if axis == "joint":
                    env = dict(TL_SUCCINCT_AXIS="ternary-price", TL_SUCCINCT_FOREST="auto")
                env.update(LC_ALL="C", TL_SUCCINCT_BUILD="fused", TL_SUCCINCT_BRANCH_BUILD=arm)
                command = ["/usr/bin/time", *timing(), "/usr/bin/nice", "-n", "16",
                           builder, name, str(n), "1", "build", image]
                result = subprocess.run(command, env=env, capture_output=True, text=True)
                require(result.returncode == 0, (result.stdout, result.stderr))
                meta = dict(t.split("=") for t in result.stdout.splitlines()[1].split()[1:])
                blob = image.read_bytes()
                checksum = sha256(blob).hexdigest()
                require(int(meta["image"]) == len(blob), graph)
                del blob
                writer.writerow([graph, axis, slot, arm, n, *[meta[k] for k in COSTS], checksum,
                                 *[meta[k] for k in TIMES], *process(result.stderr)])
                fp.flush()
                require(checksum == known[graph, axis]["sha256"], (graph, axis, arm))
                if (graph, axis, slot, arm) == ("split", "joint", 3, "paths"):
                    prove(driver, image, output / "ordered.json", checksum)
                image.unlink()
            print("verified", graph, flush=True)


def audit(directory):
    known = references()
    with (directory / "builds.csv").open() as fp:
        rows = csv.DictReader(fp)
        require(tuple(rows.fieldnames) == FIELDS, directory)
        for graph in FIXTURES:
            timings = {}
            for axis, slot, arm in jobs(graph):
                row = next(rows)
                require((row["fixture"], row["axis"], int(row["slot"]), row["builder"]) ==
                        (graph, axis, slot, arm), row)
                expected = known[graph, axis]
                require(all(row[k] == expected[k] for k in ("n", *COSTS, "sha256")), row)
                require(all(int(row[k]) > 0 for k in (*TIMES, "rss_bytes")), row)
                timings.setdefault(axis, {}).setdefault(arm, []).append(int(row["build_ns"]))
            print(graph, {axis: {k: round(median(v) / 1e6, 3) for k, v in stats.items()}
                          for axis, stats in timings.items()})
        require(next(rows, None) is None, "extra build")
    proof = json.loads((directory / "ordered.json").read_text())
    require(proof["exit"] == 0 and not proof["stderr"], proof)
    require(proof["cases"] == CASES and proof["image"] == known["split", "joint"]["sha256"], proof)
    require(len(bytes.fromhex(proof["binary"])) == 32 and proof["rss"] > 0 and proof["cpu_s"] > 0, proof)
    items = cases()
    for slot, record in zip(PROOF, proof["rows"], strict=True):
        query, expected = items[slot]
        require(slot == int(record["slot"]) and int(record["order"]) == int(spec(slot, query).split(":")[1]), record)
        require(int(record["decoded"]) == int(record["rows"]) == expected["rows"], record)
        require(int(record["fold"]) == expected["fold"] and int(record["ns"]) > 0, record)
        require(record["sha256"] == expected["sha256"] and int(record["buffered"]) > 0, record)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("data", "output", "builder", "driver"):
        parser.add_argument("--" + flag, type=Path)
    args = parser.parse_args()
    if any(vars(args).values()):
        if not all(vars(args).values()):
            parser.error("replay requires data, output, builder and driver")
        record(args.data, args.builder, args.driver, args.output)
    audit(args.output or RESULTS / "projected-build-a48")
