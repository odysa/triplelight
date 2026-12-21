"""Rotate PS alignment and signed support controls against native reverse access."""
import argparse
import csv
from pathlib import Path
import platform
from statistics import median
import subprocess
import tempfile

from evidence import DUMPS, RESULTS, require
from reverse_panel import DICTIONARIES, inspect
from transport_panel import digest

STUDY = "aligned-pos"
ARMS = ("Succinct", "Ordinal", "Signed", "SignedOrdinal", "SharedRanks", "Lattice")
SIZES = {"smoke": (32, 1), "full": (512, 2)}
ROOT = RESULTS / "forest-a40"


def record(data, output, builder, driver):
    output.mkdir()
    with tempfile.TemporaryDirectory() as folder:
        temp = Path(folder)
        env = dict(RAYON_NUM_THREADS="1", TMPDIR=folder, TL_SUCCINCT_BUILD="fused",
                   TL_SUCCINCT_SEEK="pair", LC_ALL="C")
        for graph, (n, expected) in DUMPS.items():
            case = data / f"l4-pilot-{graph}"
            source = case / "rows.bin"
            require(digest(source) == expected, source)
            require(digest(case / "db/dictionary.unified") == DICTIONARIES[graph], graph)
            paths = []
            with (output / f"{graph}.images.csv").open("x") as fp:
                writer = csv.writer(fp, lineterminator="\n")
                writer.writerow(("mode", "sha256", "bytes"))
                for mode in ("off", "cover"):
                    path = temp / f"{graph}.{mode}"
                    subprocess.run([builder, f"@{source}", str(n), "1", "build", path],
                                   env={**env, "TL_SUCCINCT_FOREST": mode}, check=True)
                    paths.append(path)
                    writer.writerow([mode, digest(path), path.stat().st_size])
            for kind, (queries, cycles) in SIZES.items():
                base = output / f"{graph}-{kind}"
                flat, cover = paths
                timing = "-l" if platform.system() == "Darwin" else "-v"
                command = ["/usr/bin/time", timing, "/usr/bin/nice", "-n", "16", driver,
                           source, case / "db", str(queries), str(cycles), STUDY,
                           flat, flat, cover, cover, cover, cover]
                with base.with_suffix(".csv").open("xb") as out, base.with_suffix(".time").open("xb") as err:
                    subprocess.run(command, stdout=out, stderr=err, env=env, check=True)
                inspect(base.with_suffix(".csv"), queries, cycles, STUDY)


def audit(directory):
    with (RESULTS / "forest-a37.csv").open() as fp:
        profiles = {(row["fixture"], row["mode"]): row for row in csv.DictReader(fp)}
    for graph, (n, _) in DUMPS.items():
        with (directory / f"{graph}.images.csv").open() as fp:
            images = list(csv.DictReader(fp))
        require([r["mode"] for r in images] == ["off", "cover"], images)
        for image in images:
            earlier = profiles[graph, image["mode"]]
            require((image["sha256"], image["bytes"]) == (earlier["sha256"], earlier["image"]), image)
        for kind, (queries, cycles) in SIZES.items():
            path = directory / f"{graph}-{kind}.csv"
            arms, _ = inspect(path, queries, cycles, STUDY)
            with path.open() as fp:
                lines = [next(fp) for _ in range(7)]
            meta = [dict((k, int(v)) for k, v in (pair.split("=") for pair in line.split()[1:]))
                    for line in lines]
            require(meta[-1]["triples"] == n and meta[-1]["queries"] == queries, graph)
            require(meta[-1]["rounds"] == cycles and meta[-1]["pos_only_allocated"] > 0, graph)
            require(meta[-1]["succinct_bytes"] == int(images[0]["bytes"]), graph)
            require(meta[-2]["dense_pos_allocated"] > 0, graph)
            for i, row in enumerate(meta[:5]):
                require(row["mode"] == i and row["image"] == int(images[int(i != 0)]["bytes"]), row)
                require(all(row[k] == 0 for k in ("replicas", "masks", "band_mask", "edges")), row)
            if kind == "full":
                for name in ("heavy", "edge", "overlap", "r1_16", "rest"):
                    group = f"count_{name}"
                    timing = {arm: median(int(r["p50_ns"]) for r in arms[arm, group])
                              for arm in ("Native", "Array", "Gallop", "Dense", *ARMS)}
                    print(graph, group, timing)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("data", "output", "builder", "driver"):
        parser.add_argument("--" + flag, type=Path)
    args = parser.parse_args()
    if any(vars(args).values()):
        if not all(vars(args).values()):
            parser.error("replay requires data, output, builder and driver")
        record(args.data, args.output, args.builder, args.driver)
    audit(args.output or ROOT)
