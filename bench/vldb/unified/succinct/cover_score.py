"""Verify citation covers independently from raw sorted rows and image suffixes."""
from collections import Counter, defaultdict
import csv
import struct

from evidence import require

K = 256
LANES = 16
FIELDS = ("policy", "subjects", "edges", "degrees", "allocated", "observed", "one_side",
          "ordered_pairs", "true_memberships_in_pairs")


def profile(source):
    raw = source.read_bytes()
    frequencies = Counter()
    predicates = set()
    last = None
    for row in struct.iter_unpack("<QQQ", raw):
        require(last is None or last < row, "citation order")
        last = row
        predicates.add(row[1])
        frequencies[row[2]] += 1
    require(len(predicates) == 1, "single-predicate control required")
    selected = sorted(frequencies, key=lambda x: (-frequencies[x], x))[:K]
    require(len(selected) == K and frequencies[selected[-1]] >= max(64, 1 + len(raw) // 24 // 4097),
            "ineligible candidates")
    ordinal = {o: i for i, o in enumerate(sorted(selected))}
    members = defaultdict(int)
    for s, _, o in struct.iter_unpack("<QQQ", raw):
        if o in ordinal:
            members[s] |= 1 << ordinal[o]
    truth = []
    for _, bits in sorted(members.items()):
        mask = 0
        for i in range(LANES):
            if bits >> (i * K // LANES) & ((1 << (K // LANES)) - 1):
                mask |= 1 << i
        truth.append((bits.bit_count(), mask))
    return truth, sum(frequencies[o]**2 for o in selected)


def explicit_table(raw, degrees):
    length = (len(degrees) + 3) // 4 * 8
    count, = struct.unpack_from("<Q", raw, len(raw) - length - 8)
    require(count == len(degrees), "class count")
    table = []
    for i, d in enumerate(sorted(degrees)):
        tag, = struct.unpack_from("<H", raw, len(raw) - length + 2 * i)
        require(tag // 16 + 1 == d and tag % 16 <= 4, (tag, d))
        bins = 1 << (tag % 16)
        for mask in range(1, 1 << bins):
            if mask.bit_count() <= d:
                expanded = sum(1 << j for j in range(LANES) if mask >> (j * bins // LANES) & 1)
                table.append((d, expanded))
    require(len(table) <= 256, "code space overflow")
    return table


def cover(image, truth):
    if image[:8] == b"TLSUCC05":
        return [65535] * len(truth), 0, 0
    pos = len(image) - 8 - 8 * ((len(truth) + 7) // 8)
    codes = image[pos:pos + len(truth)]
    require(not any(image[pos + len(truth):-8]), "code padding")
    if image[:8] == b"TLSUCC06":
        table = explicit_table(image[:pos], {d for d, _ in truth})
    else:
        require(image[:8] == b"TLSUCC07", "magic")
        require(len(set(codes)) == max(codes) + 1, "noncontiguous codes")
        table = [(0, 0)] * (max(codes) + 1)
        for code, (d, mask) in zip(codes, truth, strict=True):
            degree, old = table[code]
            require(degree in (0, d), "code shared across degrees")
            table[code] = (d, old | mask)
    masks = []
    for code, (d, mask) in zip(codes, truth, strict=True):
        degree, projected = table[code]
        require(d == degree and (mask & projected) == mask, "false negative")
        masks.append(projected)
    return masks, len(table), len(set(codes))


def record(source, images, path):
    truth, exact = profile(source)
    with path.open("x") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(FIELDS)
        for policy, image in images.items():
            masks, allocated, used = cover(image.read_bytes(), truth)
            cells = [sum(mask >> j & 1 for mask in masks) for j in range(LANES)]
            one_side = sum(cells) * (K // LANES)
            pairs = sum(x*x for x in cells) * (K // LANES)
            writer.writerow((policy, len(truth), sum(d for d, _ in truth), len({d for d, _ in truth}),
                             allocated, used, one_side, pairs, exact))
    audit(path)


def audit(path):
    with path.open() as stream:
        records = csv.DictReader(stream)
        require(tuple(records.fieldnames) == FIELDS, path)
        rows = list(records)
    by_policy = {r["policy"]: {k: int(v) for k, v in r.items() if k != "policy"} for r in rows}
    require(len(rows) == 4 and set(by_policy) == {"off", "pruned", "uniform", "adaptive"}, path)
    for k in ("subjects", "edges", "degrees", "true_memberships_in_pairs"):
        require(len({r[k] for r in by_policy.values()}) == 1, (path, k))
    for r in by_policy.values():
        require(0 <= r["observed"] <= r["allocated"] <= 256, path)
        require(r["edges"] <= r["one_side"] <= r["subjects"] * K, path)
        require(r["true_memberships_in_pairs"] <= r["ordered_pairs"] <= r["subjects"] * r["one_side"], path)
    score = [by_policy[p]["one_side"] for p in ("pruned", "adaptive", "uniform", "off")]
    require(score == sorted(score), "allocation upper bound violated")
