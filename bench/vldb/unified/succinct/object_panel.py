"""Verify every transposed ordinal, then replay separate POS and SPO controls."""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
import platform
from statistics import median
import struct
import subprocess
import tempfile

from band_score import words
from evidence import DUMPS, RESULTS, require
from forest_score import support_bytes, symbols
from joint_check import alphabet, width
from reverse_panel import DICTIONARIES, inspect
from transport_panel import digest

ROOT = RESULTS / "forest-a41"
ARM_IMAGES = ("flat", "objects", "objects", "objects", "signed")
QUERIES = 128


def tape(source):
    rows = list(struct.iter_unpack("<QQQ", source.read_bytes()))
    index = {key: j for j, key in enumerate(sorted({(p, s) for s, p, _ in rows}))}
    return sorted((o, index[p, s]) for s, p, o in rows)


def verify(blob, expected, signed):
    require(blob[:8] == b"TLSUCC11", "object axis")
    tag, n, groups = struct.unpack_from("<8sQQ", blob, 8)
    require(tag == (b"TLSUCC10" if signed else b"TLSUCC03"), "support type")
    s, start = alphabet(blob, 32)
    p, start = alphabet(blob, start)
    o, start = alphabet(blob, start)
    r, k = struct.unpack_from("<QQ", blob, start) if signed else (0, 0)
    start += support_bytes(signed, s, p, groups, k, r)
    stride = 8 * words(n)
    require(start + stride * (1 + width(groups)) + 8 == len(blob), "physical extent")
    delimiters = blob[start:start + stride]
    owners = symbols(blob, start + stride, n, groups, lsd=False)
    require(len(expected) == n, n)
    previous, runs = None, 0
    for j, (value, (obj, rank)) in enumerate(zip(owners, expected, strict=True)):
        cut = delimiters[j // 8] >> (j % 8) & 1
        require(cut == (obj != previous) and rank == value, (j, rank, value))
        previous, runs = obj, runs + cut
    require(runs == o, "object count")
    return groups, o, sha256(blob[start:-8]).hexdigest()


def record(data, output, builder, driver):
    output.mkdir()
    with tempfile.TemporaryDirectory() as folder:
        env = dict(RAYON_NUM_THREADS="1", TMPDIR=folder, TL_SUCCINCT_BUILD="fused",
                   TL_SUCCINCT_SEEK="pair", LC_ALL="C")
        for graph, (n, expected) in DUMPS.items():
            case = data / f"l4-pilot-{graph}"
            source = case / "rows.bin"
            require(digest(source) == expected, source)
            require(digest(case / "db/dictionary.unified") == DICTIONARIES[graph], graph)
            reference = tape(source)
            paths = {}
            with (output / f"{graph}.images.csv").open("x") as fp:
                writer = csv.writer(fp, lineterminator="\n")
                writer.writerow(("mode", "sha256", "bytes", "groups", "objects", "tape_sha256"))
                for mode in ("flat", "objects", "signed"):
                    path = Path(folder) / f"{graph}.{mode}"
                    signed = mode == "signed"
                    options = {**env, "TL_SUCCINCT_FOREST": "cover" if signed else "off",
                               "TL_SUCCINCT_AXIS": "off" if mode == "flat" else "object"}
                    subprocess.run([builder, f"@{source}", str(n), "1", "build", path],
                                   env=options, check=True)
                    measures = verify(path.read_bytes(), reference, signed) if mode != "flat" else ("", "", "")
                    writer.writerow([mode, digest(path), path.stat().st_size, *measures])
                    paths[mode] = path
            del reference
            for axis in ("pos", "spo"):
                study = "objects-" + axis
                base = output / f"{graph}-{axis}"
                timing = "-l" if platform.system() == "Darwin" else "-v"
                command = ["/usr/bin/time", timing, "/usr/bin/nice", "-n", "16", driver,
                           source, case / "db", str(QUERIES), "1", study, paths["flat"],
                           *[paths[mode] for mode in ARM_IMAGES]]
                with base.with_suffix(".csv").open("xb") as out, base.with_suffix(".time").open("xb") as err:
                    subprocess.run(command, stdout=out, stderr=err, env=env, check=True)
                inspect(base.with_suffix(".csv"), QUERIES, 1, study)


def audit(directory):
    with (RESULTS / "forest-a37.csv").open() as fp:
        earlier = {(r["fixture"], r["mode"]): r for r in csv.DictReader(fp)}
    for graph, (n, _) in DUMPS.items():
        with (directory / f"{graph}.images.csv").open() as fp:
            images = {r["mode"]: r for r in csv.DictReader(fp)}
        require(tuple(images) == ("flat", "objects", "signed"), graph)
        require(images["flat"]["sha256"] == earlier[graph, "off"]["sha256"], graph)
        for arm, baseline in (("objects", "off"), ("signed", "cover")):
            row = images[arm]
            m, o = int(row["groups"]), int(row["objects"])
            delta = 8 + 8 * words(n) * (width(m) - width(o))
            require(m == int(earlier[graph, baseline]["groups"]), graph)
            require(int(row["bytes"]) == int(earlier[graph, baseline]["image"]) + delta, row)
            require(len(bytes.fromhex(row["sha256"])) == len(bytes.fromhex(row["tape_sha256"])) == 32, row)
        require(images["objects"]["tape_sha256"] == images["signed"]["tape_sha256"], graph)
        for axis in ("pos", "spo"):
            path = directory / f"{graph}-{axis}.csv"
            result, _ = inspect(path, QUERIES, 1, "objects-" + axis)
            with path.open() as fp:
                meta = [dict((k, int(v)) for k, v in (pair.split("=") for pair in next(fp).split()[1:]))
                        for _ in range(7)]
            for i, arm in enumerate(ARM_IMAGES):
                require(meta[i]["mode"] == i and meta[i]["image"] == int(images[arm]["bytes"]), path)
                require(not any(meta[i][k] for k in ("replicas", "masks", "band_mask")), path)
            require(meta[-2][f"dense_{axis}_allocated"] > 0 and meta[-1][f"{axis}_only_allocated"] > 0, path)
            require(meta[-1]["triples"] == n and meta[-1]["queries"] == QUERIES, path)
            require(meta[-1]["rounds"] == 1 and meta[-1]["succinct_bytes"] == int(images["flat"]["bytes"]), path)
            for group in ("count_edge", "count_heavy", "count_overlap", "seek_hit"):
                values = {}
                for (key, batch), rows in result.items():
                    if batch == group:
                        values[key] = median(int(v["p50_ns"]) for v in rows)
                print(graph, axis, group, dict(values))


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
