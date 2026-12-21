"""Count two reverse tails on one frozen projected-row image under five traversal policies."""

import argparse
import csv
from pathlib import Path
from statistics import median
import subprocess
import tempfile

from build_panel import process, timing
from evidence import DUMPS, RESULTS, require
from object_score import source
from pair_panel import references, PROBES
from reverse_panel import DICTIONARIES, inspect
from transport_panel import digest

STUDY = "forkjoin-pos"
ARMS = ("ForkRank", "ForkFull", "ForkLocal", "ForkMerge", "ForkPlan")
MODES = {
    "ontology": ("branch", "branch-2"),
    "citations": ("branch", "branch-price"),
}


def images():
    rows = references()
    with (RESULTS / "fork-a43" / "costs.csv").open() as fp:
        for row in csv.DictReader(fp):
            rows[row["fixture"], row["mode"]] = row
    return rows


def record(data, builder, driver, output):
    output.mkdir()
    expected = images()
    for graph, modes in MODES.items():
        case = data / f"l4-pilot-{graph}"
        name, n = source(graph, data)
        require(digest(case / "db/dictionary.unified") == DICTIONARIES[graph], graph)
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            for axis in ("off", *modes):
                env = dict(LC_ALL="C", TL_SUCCINCT_AXIS=axis, TL_SUCCINCT_BUILD="fused")
                command = ["/usr/bin/nice", "-n", "16", builder, name, str(n), "1", "build", folder / axis]
                subprocess.run(command, env=env, check=True, stdout=subprocess.DEVNULL)
                require(digest(folder / axis) == expected[graph, axis]["sha256"], (graph, axis))
            for axis in modes:
                prefix = output / f"{graph}-{axis}"
                command = ["/usr/bin/time", *timing(), "/usr/bin/nice", "-n", "16", driver,
                           case / "rows.bin", case / "db", str(PROBES), "1", STUDY,
                           folder / "off", folder / axis]
                env = dict(LC_ALL="C", RAYON_NUM_THREADS="1", TL_SUCCINCT_SEEK="pair", TMPDIR=folder)
                with prefix.with_suffix(".csv").open("xb") as out, prefix.with_suffix(".time").open("xb") as err:
                    subprocess.run(command, stdout=out, stderr=err, env=env, check=True)


def audit(directory):
    expected = images()
    for graph, modes in MODES.items():
        _, oracle = inspect(RESULTS / "fork-a43" / f"{graph}-pos.csv", PROBES, 1, "fork-pos")
        for axis in modes:
            path = directory / f"{graph}-{axis}.csv"
            result, answers = inspect(path, PROBES, 1, STUDY)
            require(answers == oracle, path)
            with path.open() as fp:
                meta = [dict((k, int(v)) for k, v in (t.split("=") for t in next(fp).split()[1:]))
                        for _ in range(7)]
            for i in range(len(ARMS)):
                require(meta[i]["mode"] == i and not meta[i]["replicas"], path)
                require(meta[i]["image"] == int(expected[graph, axis]["image"]), path)
            require(meta[5]["dense_pos_allocated"] > 0 and meta[6]["pos_only_allocated"] > 0, path)
            require(meta[6]["triples"] == DUMPS[graph][0] and meta[6]["queries"] == PROBES, path)
            require(meta[6]["rounds"] == 1, path)
            require(meta[6]["succinct_bytes"] == int(expected[graph, "off"]["image"]), path)
            require(int(expected[graph, axis]["depth"]) > 0, path)
            require(int(process(path.with_suffix(".time").read_text())[-1]) > 0, path)
            for (arm, batch), records in result.items():
                if arm not in ARMS or not batch.startswith("count_"):
                    continue
                require(all(r["decoded"] == r["sorted"] == "0" for r in records), (path, arm, batch))
                require(len({int(r["buffered"]) for r in records}) == 1, (path, arm, batch))
                if arm == "ForkRank":
                    require(records[0]["buffered"] == "0", (path, arm, batch))
            for group in sorted(g for g in answers if g.startswith("count_")):
                values = {key: median(int(r["p50_ns"]) for r in rows)
                          for (key, batch), rows in result.items() if batch == group}
                print(graph, axis, group, values)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("data", "output", "builder", "driver"):
        parser.add_argument("--" + flag, type=Path)
    args = parser.parse_args()
    if any(vars(args).values()):
        if not all(vars(args).values()):
            parser.error("replay requires data, output, builder and driver")
        record(args.data, args.builder, args.driver, args.output)
    audit(args.output or RESULTS / "fork-join-a44")
