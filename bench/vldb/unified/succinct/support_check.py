"""A66 independent signed-support and moved-mask structural controls."""

import argparse
import csv
from hashlib import sha256
import json
from operator import itemgetter
from pathlib import Path
import struct
import subprocess
import tempfile

from evidence import RESULTS, require
from fork_scan_panel import fingerprints
from transport_panel import digest

OUT = RESULTS / "support-a66"
TOP = (1 << 64) - 1
GRAPHS = ("pure", "holes", "shared")
BUILD = dict(TL_SUCCINCT_AXIS="detach-0", TL_SUCCINCT_FOREST="cover", TL_SUCCINCT_BUILD="fused")
SWITCHES = ("ordinary", "eager", "frontier")
SOURCES = ("scalar", "stream", "staged")
CASES = ((0, None, 1), (0, None, 31), (0, None, 16384), (0, None, None),
         (2, None, 1), (2, None, None), (2, TOP, None))


def fixture(graph):
    def live(s, p):
        if not p:
            return True
        if graph == "pure":
            return (s - p) % (1 + p % 17) == 0
        if graph == "holes":
            return s % 17 != p % 7
        return (37 * s + 13 * (p % 8)) % 127 < 19 or 67 <= s < 151

    for s in range(257):
        for p in range(70):
            if live(s, p):
                objects = [1000 + 70 * s + p]
                if (s + 3 * p) % 4 == 0:
                    objects.extend((*range(7), TOP))
                for o in sorted(objects):
                    yield TOP if s == 256 else 13 * s, TOP if p == 69 else p, o


def expected(rows):
    pso = sorted(rows, key=itemgetter(1, 0, 2))
    for order, p, limit in CASES:
        values = rows if order == 0 else pso
        if p is not None:
            values = [r for r in values if r[1] == p]
        values = values[:limit]
        unique = {(s, y) for s, y, _ in values}
        yield (*fingerprints(values), len(unique), len({y for _, y in unique}),
               len({s for s, _ in unique}))


def record(graph, rows, out, builder, driver):
    args = []
    for slot, (order, p, limit) in enumerate(CASES):
        arg = f"{slot}:{order}"
        if p is not None:
            arg += f":{p}"
        args.append(arg if limit is None else f"{arg}/{limit}")
    with tempfile.TemporaryDirectory() as tmp:
        path, image = (Path(tmp) / name for name in ("input", "image"))
        path.write_bytes(b"".join(struct.pack("<QQQ", *r) for r in rows))
        subprocess.run([builder, f"@{path}", str(len(rows)), "1", "build", image],
                       env=BUILD, check=True, stdout=subprocess.DEVNULL)
        with image.open("rb") as stream:
            require(stream.read(8) == b"TLSUCC14", graph)
        receipt = dict(graph=graph, inputs=digest(path), edges=len(rows), build=BUILD,
                       bytes=image.stat().st_size, image=digest(image),
                       builder=digest(builder), driver=digest(driver))
        with (out / f"{graph}.json").open("x") as stream:
            print(json.dumps(receipt, sort_keys=True, indent=2), file=stream)
        with (out / f"{graph}.csv").open("x") as stream:
            writer = None
            for mode in SWITCHES:
                for source in SOURCES:
                    run = subprocess.run([driver, image, "proof", *args], check=True,
                                         text=True, capture_output=True,
                                         env=dict(TL_SUCCINCT_CONTINUATION=mode,
                                                  TL_SUCCINCT_FRONTIER_SOURCE=source))
                    require(not run.stderr, run.stderr)
                    for row in csv.DictReader(run.stdout.splitlines()):
                        row.pop("ns")
                        entry = dict(mode=mode, source=source, **row)
                        if writer is None:
                            writer = csv.DictWriter(stream, entry, lineterminator="\n")
                            writer.writeheader()
                        writer.writerow(entry)
                    stream.flush()


def audit(graph, rows, folder):
    header = json.loads((folder / f"{graph}.json").read_text())
    data = b"".join(struct.pack("<QQQ", *r) for r in rows)
    require(header["inputs"] == sha256(data).hexdigest() and header["graph"] == graph, graph)
    require(header["build"] == BUILD and header["edges"] == len(rows), header)
    require(header["bytes"] > 0 and all(len(bytes.fromhex(header[key])) == 32
                                        for key in ("image", "builder", "driver")), header)
    reference = list(expected(rows))
    stable = {}
    with (folder / f"{graph}.csv").open() as stream:
        records = csv.DictReader(stream)
        for mode in SWITCHES:
            for source in SOURCES:
                counts = []
                for i, (n, fold, proof, groups, touched, subjects) in enumerate(reference):
                    row = next(records)
                    order = CASES[i][0]
                    require((row.pop("mode"), row.pop("source")) == (mode, source), row)
                    require(row.pop("sha256") == proof and "ns" not in row, row)
                    r = {k: int(v) for k, v in row.items()}
                    require(min(r.values()) >= 0 and r["decoded"] == r["rows"] == n, row)
                    require((r["slot"], r["order"], r["fold"]) == (i, order, fold), row)
                    require(r["groups"] == groups and r["touched"] == touched, row)
                    scalar = dict(ordinary=groups, eager=0, frontier=touched)[mode]
                    require(r["scalar_groups"] == scalar and r["declined"] == 0, row)
                    require(0 <= r["board_bytes"] < r["peak_bytes"] <= 64 << 20, row)
                    if order != 0 or source == "scalar":
                        require(r["board_subjects"] == r["board_bytes"] == 0, row)
                    else:
                        skipped = int(source == "staged")
                        require(subjects <= skipped + r["board_subjects"] <= subjects + 63, row)
                        require(bool(r["board_bytes"]) == (subjects > skipped), row)
                    if source == "scalar" or graph == "pure":
                        require(r["residuals"] == 0, row)
                    outside = r["read_bytes"] - r["support_bytes"]
                    require(stable.setdefault((mode, i), outside) == outside > 0, row)
                    counts.append(r["support_bytes"])
                if mode == "frontier":
                    print(graph, source, header["bytes"], counts)
        require(next(records, None) is None, "extra rows")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("builder", "driver", "output"):
        parser.add_argument(f"--{field}", type=Path)
    args = parser.parse_args()
    if args.builder or args.driver or args.output:
        if not (args.builder and args.driver and args.output):
            parser.error("replay requires --builder --driver --output")
        args.output.mkdir(exist_ok=True)
    for graph in GRAPHS:
        rows = list(fixture(graph))
        require(all(x < y for x, y in zip(rows, rows[1:])), graph)
        if args.output:
            record(graph, rows, args.output, args.builder, args.driver)
        audit(graph, rows, args.output or OUT)


if __name__ == "__main__":
    main()
