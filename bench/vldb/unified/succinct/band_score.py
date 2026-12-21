"""Independently count occupied prefixes and exhaustively price the pilot chains."""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
from itertools import groupby
from pathlib import Path
import struct

from evidence import DUMPS, RESULTS, read, require

FIELDS = ("fixture", "base", "source_rows", "excluded", "suffix_width", "packets")


def ceiling(x, y):
    return (x + y - 1) // y


def words(n):
    return ceiling(n, 64) + ceiling(n, 512)


def exclusions(rows):
    # Recompute A12 admission directly with one subject set per candidate.
    frequencies = Counter(o for _, _, o in rows)
    floor = max(len(rows) // 4097 + 1, 64)
    candidates = [o for o in sorted(frequencies, key=lambda o: (-frequencies[o], o))
                  if frequencies[o] >= floor][:256]
    support = {o: set() for o in candidates}
    pairs = defaultdict(Counter)
    for s, p, o in rows:
        if o in support:
            support[o].add(s)
            pairs[o][p] += 1
    accepted, universe, degrees = set(), set(), []
    for o in candidates:
        universe.update(support[o])
        degrees.extend(pairs[o].values())
        n = len(universe)
        lanes = next(64 // width for width in (8, 16, 32, 64) if n <= 1 << width)
        cost = sum(1 + min(words(n), ceiling(min(d, n - d), lanes)) for d in degrees)
        if len(degrees) > 256 or cost * 8 > len(rows):
            break
        accepted.add(o)
    return accepted


def histogram(rows, removed):
    labels = {o: i for i, o in enumerate(sorted({o for _, _, o in rows} - removed))}
    m = [0] * ((len(labels) - 1).bit_length() + 1)
    for _, group in groupby(rows, lambda t: t[:2]):
        objects = [labels[o] for _, _, o in group if o not in removed]
        if objects:
            for j in range(len(m)):
                m[j] += len({o >> j for o in objects})
    return m


def record(data, path):
    with path.open("x") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(FIELDS)
        for graph, (n, digest) in DUMPS.items():
            raw = (data / f"l4-pilot-{graph}/rows.bin").read_bytes()
            require(sha256(raw).hexdigest() == digest, graph)
            rows = list(struct.iter_unpack("<QQQ", raw))
            require(len(rows) == n and all(x < y for x, y in zip(rows, rows[1:])), graph)
            for base, excluded in (("core", set()), ("shared", exclusions(rows))):
                for j, count in enumerate(histogram(rows, excluded)):
                    writer.writerow((graph, base, n, len(excluded), j, count))


def cost(counts, mask):
    active = [j for j in range(1, len(counts)-1) if mask >> j & 1]
    bands = [0, *active, len(counts)-1]
    total = sum((1 + hi - lo) * words(counts[lo]) for lo, hi in zip(bands, bands[1:]))
    if active:
        total += 2  # magic and cut mask
        groups = counts[-1]
        surplus = counts[0] - counts[active[-1]]
        if surplus:
            shift = (surplus // groups).bit_length()
            total += words(groups + (surplus >> shift)) + ceiling(groups * shift, 64)
    return 8 * total


def audit(path):
    groups = defaultdict(list)
    with path.open() as stream:
        records = csv.DictReader(stream)
        require(tuple(records.fieldnames) == FIELDS, path)
        for row in records:
            graph, base = row["fixture"], row["base"]
            require(int(row["source_rows"]) == DUMPS[graph][0], row)
            require((base == "core") == (int(row["excluded"]) == 0), row)
            counts = groups[graph, base]
            require(len(counts) == int(row["suffix_width"]), row)
            counts.append(int(row["packets"]))
    require(len(groups) == 4, path)
    for (graph, base), counts in sorted(groups.items()):
        require(counts == sorted(counts, reverse=True) and counts[-1] > 0, path)
        width = len(counts) - 1
        require(2 <= width <= 20, path)
        # Exhaustive masks, independent of the Rust shortest-path recurrence.
        costs = {m: cost(counts, m) for m in range(0, 1 << width, 2)}
        fixed = None
        for policy in ("off", "one", "optimal"):
            meta, _ = read(RESULTS / f"a18-{base}-{policy}" / f"{graph}.csv")
            mask, image = (int(meta[key]) for key in ("band_mask", "image"))
            cap = {"off": 0, "one": 1, "optimal": width}[policy]
            best = min(price for bits, price in costs.items() if bits.bit_count() <= cap)
            require(costs[mask] == best and mask.bit_count() <= cap, (graph, base, policy))
            if fixed is None:
                fixed = image - costs[0]
            require(image == fixed + best, (graph, base, mask, image))
        print(f"{graph} {base} verified {len(costs)} plans and all three measured images")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if bool(args.data) != bool(args.output):
        parser.error("regeneration requires --data and --output")
    if args.data:
        record(args.data, args.output)
    audit(args.output or RESULTS / "bands/packets.csv")
