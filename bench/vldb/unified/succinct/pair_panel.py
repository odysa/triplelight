"""Audit projection bytes, independently verify both matchings, rotate against A1 and A41."""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
import platform
from statistics import median
import subprocess
import tempfile

from band_score import ceiling, words
from build_panel import process, timing
from evidence import DUMPS, RESULTS, require
from forest_score import FIXTURES, COSTS, TIMES
from joint_check import width
from object_score import measure, source
from pair_check import inspect, source_rows
from reverse_panel import DICTIONARIES, inspect as check_panel
from transport_panel import digest

FIELDS = ("fixture", "mode", "n", "groups", "objects", "shift", "moved", "packed",
          *COSTS, "sha256", *TIMES, "real_s", "user_s", "sys_s", "rss_bytes")
MODES = ("paired-6", "paired", "paired-12", "paired-15")
ARMS = ("paired-6", "paired", "paired-12", "object", "paired-15")
PROBES = 128


def run_panel(driver, graph, data, folder, output, *, family="paired", variants=ARMS):
    case = data / f"l4-pilot-{graph}"
    require(digest(case / "db/dictionary.unified") == DICTIONARIES[graph], graph)
    for axis in ("pos", "spo"):
        study = family + "-" + axis
        prefix = output / f"{graph}-{axis}"
        command = ["/usr/bin/time", "-l" if platform.system() == "Darwin" else "-v",
                   "/usr/bin/nice", "-n", "16", driver, case / "rows.bin", case / "db",
                   str(PROBES), "1", study, folder / "off", *[folder / x for x in variants]]
        env = dict(LC_ALL="C", RAYON_NUM_THREADS="1", TL_SUCCINCT_SEEK="pair", TMPDIR=folder)
        with prefix.with_suffix(".csv").open("xb") as out, prefix.with_suffix(".time").open("xb") as err:
            subprocess.run(command, stdout=out, stderr=err, env=env, check=True)
        check_panel(prefix.with_suffix(".csv"), PROBES, 1, study)


def references():
    with (RESULTS / "object-a41" / "costs.csv").open() as fp:
        return {(r["fixture"], r["mode"]): r for r in csv.DictReader(fp)}


def record(data, builder, driver, output):
    output.mkdir()
    reference = references()
    with (output / "costs.csv").open("x") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(FIELDS)
        for graph in FIXTURES:
            name, n = source(graph, data)
            real = graph in DUMPS
            expected = source_rows(Path(name[1:])) if real else None
            with tempfile.TemporaryDirectory() as temp:
                folder = Path(temp)
                for mode in (("off", "object", *MODES) if real else MODES):
                    image = folder / mode
                    command = ["/usr/bin/time", *timing(), "/usr/bin/nice", "-n", "16",
                               builder, name, str(n), "1", "build", image]
                    env = dict(LC_ALL="C", TL_SUCCINCT_AXIS=mode, TL_SUCCINCT_BUILD="fused")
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
                    run_panel(driver, graph, data, folder, output)
                    smoke, _ = measure(builder, name, n, None, "paired")
                    (output / f"{graph}-smoke.csv").write_text(smoke)


def results(directory, graph, arms, *, family="paired", variants=ARMS, smoke="paired"):
    with (directory / f"{graph}-smoke.csv").open() as fp:
        require(f" n={DUMPS[graph][0]} probes=128" in next(fp), graph)
        require(f"image={arms[smoke]['image']} " in next(fp), graph)
        probes = list(csv.DictReader(line for line in fp if not line.startswith("#")))
    with (RESULTS / "object-a41" / f"{graph}-off.csv").open() as fp:
        reference = list(csv.DictReader(line for line in fp if not line.startswith("#")))
    for row, expected in zip(probes, reference, strict=True):
        require(all(row[k] == expected[k] for k in ("operation", "calls", "matched")), row)
    for axis in ("pos", "spo"):
        path = directory / f"{graph}-{axis}.csv"
        result, _ = check_panel(path, PROBES, 1, family + "-" + axis)
        with path.open() as fp:
            meta = [dict((k, int(v)) for k, v in (t.split("=") for t in next(fp).split()[1:]))
                    for _ in range(7)]
        for i, mode in enumerate(variants):
            require(meta[i]["mode"] == i, path)
            for key in ("image", "replicas"):
                require(meta[i][key] == int(arms[mode][key]), path)
        require(meta[-2][f"dense_{axis}_allocated"] > 0 and meta[-1][f"{axis}_only_allocated"] > 0, path)
        require(meta[-1]["triples"] == DUMPS[graph][0] and meta[-1]["queries"] == PROBES, path)
        require(meta[-1]["rounds"] == 1 and meta[-1]["succinct_bytes"] == int(arms["off"]["image"]), path)
        for group in ("count_edge", "count_heavy", "seek_hit", "seek_bound"):
            values = {key: median(int(r["p50_ns"]) for r in rows)
                      for (key, batch), rows in result.items() if batch == group}
            print(graph, axis, group, values)


def audit(directory):
    reference = references()
    with (directory / "costs.csv").open() as fp:
        rows = csv.DictReader(fp)
        require(tuple(rows.fieldnames) == FIELDS, directory)
        for graph in FIXTURES:
            arms = {mode: reference[graph, mode] for mode in ("off", "object")}
            flat = arms["off"]
            n, o = int(flat["n"]), int(flat["objects"])
            stream = 8 * words(n)
            for mode in MODES:
                row = next(rows)
                require((row["fixture"], row["mode"]) == (graph, mode), row)
                require(all(row[k] == flat[k] for k in ("objects", "n", "groups")), row)
                require(len(bytes.fromhex(row["sha256"])) == 32, row)
                require(all(int(row[k]) > 0 for k in (*TIMES, "rss_bytes")), row)
                d = int(mode[7:]) if "-" in mode else min(15, ceiling(width(n), 2))
                moved, body = int(row["moved"]), int(row["packed"])
                require(d == int(row["shift"]) and 0 <= moved <= n and body % 8 == 0, row)
                levels = width(ceiling(n, 1 << d))
                require(int(row["replicas"]) == levels * stream, row)
                expected = int(flat["image"]) + 16 + stream * (2 + 2 * levels - width(o))
                expected += 8 * ceiling(moved, 64) + body
                require(int(row["image"]) == sum(int(row[k]) for k in COSTS[1:]) == expected, row)
                arms[mode] = row
            if graph == "split":
                require(arms["paired"]["sha256"] == arms["paired-12"]["sha256"], graph)
            print(graph, [(k, int(v["image"]), int(v.get("moved", 0))) for k, v in arms.items()])
            if graph in DUMPS:
                results(directory, graph, arms)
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
    audit(args.output or RESULTS / "paired-a42")
