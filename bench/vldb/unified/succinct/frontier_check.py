"""A65 structural comparison. Require independent SPO and PSO first-page proofs."""

import argparse
import csv
import json
from operator import itemgetter
from pathlib import Path
import struct
import subprocess
import tempfile

from evidence import DUMPS, RESULTS, require
from fork_scan_panel import fingerprints
from moved_panel import known, policy
from transport_panel import digest

HERE = RESULTS / "frontier-a65"
CASES = ((1, 0, 1), (31, 0, 31), (16384, 0, 16384), (3, 2, 16384))
MODES = ("off", "eager", "frontier")
METERS = ("touched", "scalar_groups", "started", "probed", "seeded", "direct", "declined",
          "peak_bytes")


def independent(path, graph):
    n, stamp = DUMPS[graph]
    require(digest(path) == stamp, graph)
    rows = list(struct.iter_unpack("<QQQ", path.read_bytes()))
    require(len(rows) == n and all(x < y for x, y in zip(rows, rows[1:])), graph)
    pso = sorted(rows, key=itemgetter(1, 0, 2))
    return [fingerprints((rows if order == 0 else pso)[:limit])
            for _, order, limit in CASES]


def replay(path, graph, builder, driver):
    expected = known(graph)["moved"]["sha256"]
    with tempfile.TemporaryDirectory() as tmp:
        image = Path(tmp) / "image"
        subprocess.run([builder, f"@{path}", str(DUMPS[graph][0]), "1", "build", image],
                       env=policy(graph, "moved"), check=True, stdout=subprocess.DEVNULL)
        require(digest(image) == expected, (graph, expected))
        result = {}
        for mode in MODES:
            args = [f"{slot}:{order}/{limit}" for slot, order, limit in CASES]
            run = subprocess.run([driver, image, "proof", *args], check=True,
                                 env={"TL_SUCCINCT_CONTINUATION": mode},
                                 text=True, capture_output=True)
            require(not run.stderr, run.stderr)
            result[mode] = list(csv.DictReader(run.stdout.splitlines()))
            for r in result[mode]:
                r.pop("ns")
    return result


def check(graph, record):
    columns = dict(ontology=24, citations=113)[graph]
    require(set(record) == {"source", "image", "independent", "runs"}, record.keys())
    require(record["source"] == DUMPS[graph][1], graph)
    require(record["image"] == known(graph)["moved"]["sha256"], graph)
    require(set(record["runs"]) == set(MODES), graph)
    for mode in MODES:
        observations = record["runs"][mode]
        for query, oracle, row in zip(CASES, record["independent"], observations, strict=True):
            slot, order, limit = query
            values = {k: int(v) for k, v in row.items() if k != "sha256"}
            require((values["slot"], values["order"], values["rows"]) == query, row)
            require((limit, values["fold"], row["sha256"]) == tuple(oracle), row)
            require("ns" not in values and values["decoded"] == limit, row)
            require(min(values.values()) >= 0 and values["read_bytes"] > 0, row)
            touched, scalar, started, probed, seeded, direct, bad, peak = (values[k] for k in METERS)
            if mode == "off":
                require(all(values[k] == 0 for k in METERS), row)
                continue
            require(1 <= touched <= (5 if graph == "ontology" else 1), row)
            require(scalar == (0 if mode == "eager" else touched), row)
            require(started <= touched and probed == started * columns, row)
            require(seeded <= probed and direct <= limit and not bad, row)
            require(0 < peak <= 64 * 1024 * 1024, row)
            if limit == 1 and mode == "frontier":
                require(touched == 1 and started == 0, row)
        print(graph, mode, [int(r["read_bytes"]) for r in observations])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("builder", "driver", "data", "output"):
        parser.add_argument(f"--{field}", type=Path)
    args = parser.parse_args()
    if args.builder or args.driver or args.output:
        if not (args.builder and args.driver and args.data and args.output):
            parser.error("replay requires --builder --driver --data --output")
        args.output.mkdir(exist_ok=True)
    for graph in DUMPS:
        file = f"{graph}.json"
        if args.data:
            path = args.data / f"l4-pilot-{graph}" / "rows.bin"
            oracle = independent(path, graph)
        if args.output:
            result = dict(source=DUMPS[graph][1], image=known(graph)["moved"]["sha256"],
                          independent=oracle, runs=replay(path, graph, args.builder, args.driver))
            with (args.output / file).open("x") as stream:
                print(json.dumps(result, indent=2, sort_keys=True), file=stream)
        record = json.loads(((args.output or HERE) / file).read_text())
        check(graph, record)
        if args.data:
            require(record["independent"] == [list(x) for x in oracle], graph)


if __name__ == "__main__":
    main()
