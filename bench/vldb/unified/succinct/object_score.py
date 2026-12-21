"""Check exact orientation prices, image identities and all six ordered scans."""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
import tempfile

from band_score import words
from build_panel import process, timing
from evidence import DUMPS, RESULTS, require
from forest_score import FIXTURES, COSTS, TIMES
from joint_check import alphabet, width
from transport_panel import digest, DUMP

FIELDS = ("fixture", "mode", "n", "groups", "objects", "magic", *COSTS, "sha256",
          *TIMES, "real_s", "user_s", "sys_s", "rss_bytes")
MODES = ("off", "object", "price")
SCANS = ("spo", "sop", "pso", "pos", "osp", "ops")


def source(graph, data):
    if graph not in DUMPS and graph != "split":
        return graph, 1_000_000
    folder = "l4-10m-adaptive" if graph == "split" else f"l4-pilot-{graph}"
    path = data / folder / "rows.bin"
    n, check = DUMPS.get(graph, (10_000_000, DUMP))
    require(digest(path) == check, path)
    return f"@{path}", n


def measure(driver, name, n, dest, mode):
    env = dict(LC_ALL="C", TL_SUCCINCT_AXIS=mode, TL_SUCCINCT_BUILD="fused",
               TL_SUCCINCT_SEEK="pair", TL_SUCCINCT_ALIGN="direct")
    command = ["/usr/bin/time", *timing(), "/usr/bin/nice", "-n", "16", driver,
               name, str(n), "1" if dest else "128"]
    if dest:
        command.extend(["build", dest])
    result = subprocess.run(command, env=env, text=True, capture_output=True)
    require(result.returncode == 0, (result.stdout, result.stderr))
    if not dest:
        return result.stdout, result.stderr
    meta = dict(t.split("=") for t in result.stdout.splitlines()[1].split()[1:])
    blob = dest.read_bytes()
    dest.unlink()
    magic = blob[:8]
    start = 8 if magic == b"TLSUCC11" else 0
    tag, count, groups = struct.unpack_from("<8sQQ", blob, start)
    require(tag == b"TLSUCC03" and count == n and len(blob) == int(meta["image"]), name)
    _, start = alphabet(blob, start + 24)
    _, start = alphabet(blob, start)
    objects, start = alphabet(blob, start)
    return (groups, objects, magic.decode(), *[meta[k] for k in COSTS], sha256(blob).hexdigest(),
            *[meta[k] for k in TIMES], *process(result.stderr))


def record(data, driver, output):
    output.mkdir()
    with tempfile.TemporaryDirectory() as temp, (output / "costs.csv").open("x") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(FIELDS)
        for graph in FIXTURES:
            name, n = source(graph, data)
            for mode in MODES:
                values = measure(driver, name, n, Path(temp) / "image", mode)
                writer.writerow((graph, mode, n, *values))
                fp.flush()
            if graph in DUMPS:
                for mode in MODES[:2]:
                    out, err = measure(driver, name, n, None, mode)
                    (output / f"{graph}-{mode}.csv").write_text(out)
                    (output / f"{graph}-{mode}.time").write_text(err)


def scans(directory, graph, n, arms):
    counts = {}
    for mode in MODES[:2]:
        with (directory / f"{graph}-{mode}.csv").open() as fp:
            require(f" n={n} probes=128" in next(fp), graph)
            require(f"image={arms[mode]['image']} " in next(fp), graph)
            results = list(csv.DictReader(line for line in fp if not line.startswith("#")))
        require(len(results) == 24, graph)
        expected = {f"scan_{order}" for order in SCANS}
        expected.update(f"{op}_{axis}" for axis in ("sp", "so", "po") for op in (
            "adjacency", "seek", "count", "contains", "intersect", "common"))
        for row in results:
            op = row["operation"]
            expected.remove(op)
            calls = int(row["calls"])
            matched = int(row["matched"])
            require(calls == (1 if op.startswith("scan_") else 128), row)
            require(counts.setdefault(op, matched) == matched, row)
            if calls == 1:
                require(matched == n, row)
            if op.startswith(("seek_", "contains_")):
                require(matched == 128, row)
        require(not expected, graph)
        print(graph, mode, [round(int(r["ns"]) / 1e6, 1) for r in results if r["calls"] == "1"])


def audit(directory):
    with (RESULTS / "forest-a37.csv").open() as fp:
        reference = {r["fixture"]: r for r in csv.DictReader(fp) if r["mode"] == "off"}
    with (directory / "costs.csv").open() as fp:
        rows = csv.DictReader(fp)
        require(tuple(rows.fieldnames) == FIELDS, directory)
        for graph in FIXTURES:
            arms = {}
            for mode in MODES:
                r = next(rows)
                require((r["fixture"], r["mode"]) == (graph, mode), r)
                require(r["groups"] == reference[graph]["groups"] and r["n"] == reference[graph]["n"], r)
                require(len(bytes.fromhex(r["sha256"])) == 32, r)
                require(int(r["image"]) == sum(int(r[k]) for k in COSTS[1:]) and not int(r["replicas"]), r)
                require(all(int(r[k]) > 0 for k in (*TIMES, "rss_bytes")), r)
                arms[mode] = r
            flat, obj, choice = arms.values()
            require(flat["sha256"] == reference[graph]["sha256"], flat)
            require(flat["magic"] == "TLSUCC03" and obj["magic"] == "TLSUCC11", graph)
            require(len({r["objects"] for r in arms.values()}) == 1, graph)
            n = int(flat["n"])
            delta = 8 + 8 * words(n) * (width(int(flat["groups"])) - width(int(flat["objects"])))
            require(int(obj["image"]) - int(flat["image"]) == delta, graph)
            require(choice["sha256"] == (obj if delta < 0 else flat)["sha256"], choice)
            print(graph, "delta", delta)
            if graph in DUMPS:
                scans(directory, graph, n, arms)
        require(next(rows, None) is None, "extra receipts")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("data", "output", "driver"):
        parser.add_argument("--" + flag, type=Path)
    args = parser.parse_args()
    if any(vars(args).values()):
        if not all(vars(args).values()):
            parser.error("replay requires data, output and driver")
        record(args.data, args.driver, args.output)
    audit(args.output or RESULTS / "object-a41")
