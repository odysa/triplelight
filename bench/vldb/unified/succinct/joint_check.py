"""Force each A20 candidate, parse the physical image and compare the sweep."""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
import tempfile

from band_score import ceiling, words
from evidence import DUMPS, RESULTS, SYNTHETIC, assemble, choices, joint_env, read, require, stem

FIXTURES = (*DUMPS, *SYNTHETIC)
SHAPE = ("rows", "support", "residual", "mask", "bytes")
COST = ("payload", "navigation", "framing", "replicas")
TIMES = ("build_ns", "write_ns", "open_ns")
FIELDS = ("fixture", *SHAPE, "magic", "groups", *COST, "sha256", *TIMES)


def width(n):
    return (max(1, n) - 1).bit_length()


def alphabet(image, start):
    mode, n = struct.unpack_from("<QQ", image, start)
    if mode in (0, 1, 2):
        size = 2 + (n if mode == 0 else mode)
    elif mode in (3, 4):
        amount, = struct.unpack_from("<Q", image, start + 16)
        size = 4 + (words(amount) if mode == 3 else amount)
    else:
        require(mode == 5, mode)
        shift, high = struct.unpack_from("<QQ", image, start + 16)
        size = 5 + words(high) + ceiling(n * shift, 64)
    return n, start + 8 * size


def header(image):
    """Find the terminal section via actual delimiter populations."""
    cuts, start = 0, 0
    if image[:8] == b"TLSUCC08":
        cuts, = struct.unpack_from("<Q", image, 8)
        start = 16
    magic, n, groups = struct.unpack_from("<8sQQ", image, start)
    _, pos = alphabet(image, start + 24)
    p, pos = alphabet(image, pos)
    o, pos = alphabet(image, pos)
    pos += 8 * words(groups) * (1 + width(p))
    split = [0, *(j for j in range(1, width(o)) if cuts >> j & 1), width(o)]
    require(len(split) == cuts.bit_count() + 2, "invalid mask")
    parent = n
    for lo, hi in zip(split, split[1:]):
        packets = parent
        bits = image[pos:pos + 8 * ceiling(packets, 64)]
        parent = int.from_bytes(bits, "little").bit_count()
        pos += 8 * words(packets) * (1 + hi - lo)
    require(parent == groups, "invalid delimiter")
    if n > packets:
        excess = n - packets
        shift = (excess // groups).bit_length()
        pos += 8 * (words(groups + (excess >> shift)) + ceiling(groups * shift, 64))
    if magic == b"TLSUCC03":
        require(pos == len(image) - 8, "unexpected suffix")
        rows = support = 0
    else:
        require(magic in (b"TLSUCC05", b"TLSUCC07"), magic)
        rows, support = struct.unpack_from("<QQ", image, pos)
        require(alphabet(image, pos + 16)[0] == support, "support length")
    return [rows, support, n, cuts, len(image), magic.decode(), groups]


def record(data, path):
    sources = {}
    for name, (n, digest) in DUMPS.items():
        source = data / f"l4-pilot-{name}/rows.bin"
        require(sha256(source.read_bytes()).hexdigest() == digest, source)
        sources[name] = (f"@{source}", n)
    with tempfile.TemporaryDirectory() as temp:
        scratch = Path(temp)
        exe = assemble(scratch, "joint-proof", "uniform")
        dest = scratch / "image"
        with path.open("x") as fp:
            writer = csv.writer(fp, lineterminator="\n")
            writer.writerow(FIELDS)
            for graph in FIXTURES:
                source, n = sources.get(graph, (graph, 1_000_000))
                for option in choices(RESULTS / "a20-0" / f"{stem(graph)}.csv"):
                    goal = f"rows:{option['rows']}"
                    out = subprocess.check_output([exe, source, str(n), "1", "build", dest],
                                                  env=joint_env(goal, trace=False), text=True)
                    meta = dict(t.split("=") for t in out.splitlines()[1].split()[1:])
                    image = dest.read_bytes()
                    dest.unlink()
                    fields = header(image)
                    require(fields[:len(SHAPE)] == [option[k] for k in SHAPE], (graph, option, fields))
                    require(int(meta["image"]) == len(image), graph)
                    writer.writerow([graph, *fields, *[meta[k] for k in COST],
                                     sha256(image).hexdigest(), *[meta[k] for k in TIMES]])
                    fp.flush()


def audit(path):
    with (RESULTS / "build-a18.csv").open() as fp:
        roots = {r["fixture"]: r["sha256"] for r in csv.DictReader(fp) if r["arm"] == "a18-core-optimal"}
    wanted, chosen = {}, {}
    for graph in FIXTURES:
        for policy in ("0", "1", "5"):
            source = RESULTS / f"a20-{policy}" / f"{stem(graph)}.csv"
            for option in choices(source):
                key = graph, option["rows"]
                shape = [option[k] for k in SHAPE]
                require(wanted.setdefault(key, shape) == shape, key)
                if option["selected"]:
                    meta, _ = read(source)
                    cost = [meta[k] for k in COST]
                    require(chosen.setdefault(key, cost) == cost, key)
    with path.open() as fp:
        records = csv.DictReader(fp)
        require(tuple(records.fieldnames) == FIELDS, path)
        for row in records:
            graph = row["fixture"]
            key = graph, int(row["rows"])
            require(wanted.pop(key) == [int(row[k]) for k in SHAPE], key)
            require(int(row["bytes"]) == sum(int(row[k]) for k in COST), key)
            require(int(row["replicas"]) == 0 and int(row["groups"]) <= int(row["residual"]), key)
            require(all(int(row[k]) > 0 for k in TIMES), key)
            require(len(bytes.fromhex(row["sha256"])) == 32, key)
            if key[1] == 0:
                require(row["magic"] == "TLSUCC03" and row["sha256"] == roots[graph], key)
            else:
                require(row["magic"] in ("TLSUCC05", "TLSUCC07"), key)
            if key in chosen:
                require([row[k] for k in COST] == chosen[key], key)
        require(not wanted, "missing candidates")
        print(f"Checked {records.line_num - 1} actual image profiles and {len(roots)} core digests.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if bool(args.data) != bool(args.output):
        parser.error("regeneration requires --data and --output")
    if args.data:
        record(args.data, args.output)
    audit(args.output or RESULTS / "bands/price-check.csv")
