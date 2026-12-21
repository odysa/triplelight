"""Verify citation covers independently from raw sorted rows and image suffixes."""
from collections import Counter, defaultdict
import csv
import struct

from evidence import require

K = 256
LANES = 16
FIELDS = ("policy", "subjects", "edges", "degrees", "allocated", "observed", "one_side",
          "ordered_pairs", "true_memberships_in_pairs")


def members_by_subject(source):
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
    return [bits for _, bits in sorted(members.items())], sum(frequencies[o]**2 for o in selected)


def profile(source):
    members, exact = members_by_subject(source)
    truth = []
    for bits in members:
        mask = 0
        for i in range(LANES):
            if bits >> (i * K // LANES) & ((1 << (K // LANES)) - 1):
                mask |= 1 << i
        truth.append((bits.bit_count(), mask))
    return truth, exact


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


ENVELOPE_FIELDS = (
    "policy", "subjects", "enabled", "exact_classes", "singletons", "guaranteed_edges",
    "possible_pairs", "guaranteed_pairs", "true_pairs", "tests",
)


def package(members, codes):
    """Count incidence from the source alone, including degree and class checks."""
    grouped = defaultdict(list)
    for code, row in zip(codes, members, strict=True):
        grouped[code].append(row)
    require(set(grouped) == set(range(len(grouped))), "noncontiguous codes")
    partition = []
    width = K // LANES
    for group in grouped.values():
        require(len({r.bit_count() for r in group}) == 1, "mixed degree")
        histogram = [0] * K
        for row in group:
            while row:
                bit = row & -row
                histogram[bit.bit_length()-1] += 1
                row ^= bit
        coarse = [any(histogram[j:j + width]) for j in range(0, K, width)]
        exact = all(n in (0, len(group)) for n in histogram)
        partition.append((len(group), exact, histogram, coarse))
    return partition


def evaluate(partition, mode):
    """All ordered support pairs including self, before shortcutting equal inputs."""
    enabled = [(n, exact, hist, bins) for n, exact, hist, bins in partition
               if mode == "all" or (mode == "shared" and not exact)]
    guaranteed = possible = certain = truth = tests = 0
    for j in range(K):
        i = j // (K // LANES)
        coarse = sum(n for n, _, _, bins in partition if bins[i])
        covered = sum(n for n, _, _, bins in enabled if bins[i])
        actual = sum(hist[j] for _, _, hist, _ in partition)
        active = sum(hist[j] for _, _, hist, _ in enabled)
        may = sum(n for n, _, hist, _ in enabled if hist[j])
        must = sum(n for n, _, hist, _ in enabled if hist[j] == n)
        require(must <= active <= may <= covered <= coarse and active <= actual <= coarse, "bounds")
        guaranteed += must
        possible += coarse**2 - covered**2 + may**2
        certain += must**2
        truth += actual**2
        # Both enabled -> full-grid envelopes. Otherwise pay coarse verification.
        tests += ((coarse + actual) * coarse - (covered + active) * covered
                  + (may + active) * (may - must))
    return (mode, sum(e[0] for e in partition), sum(e[0] for e in enabled),
            sum(e[1] for e in enabled), sum(e[0] == 1 for e in enabled),
            guaranteed, possible, certain, truth, tests)


def record_envelopes(source, image, path):
    members, truth = members_by_subject(source)
    raw = image.read_bytes()
    require(raw[:8] == b"TLSUCC07", "expected byte partition")
    pos = len(raw) - 8 - 8 * ((len(members) + 7) // 8)
    require(not any(raw[pos + len(members):-8]), "padding")
    partition = package(members, raw[pos:pos + len(members)])
    with path.open("x") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(ENVELOPE_FIELDS)
        for mode in ("off", "shared", "all"):
            row = evaluate(partition, mode)
            require(row[-2] == truth, "true pair count")
            writer.writerow(row)
    audit_envelopes(path)


def audit_envelopes(path):
    with path.open() as stream:
        records = csv.DictReader(stream)
        require(tuple(records.fieldnames) == ENVELOPE_FIELDS, path)
        rows = list(records)
    require([r["policy"] for r in rows] == ["off", "shared", "all"], path)
    previous = None
    for row in rows:
        r = {k: int(v) for k, v in row.items() if k != "policy"}
        require(0 <= r["enabled"] <= r["subjects"], path)
        require(0 <= r["singletons"] <= r["exact_classes"] <= 256, path)
        require(row["policy"] == "all" or r["exact_classes"] == 0, path)
        require(0 <= r["guaranteed_edges"] <= r["guaranteed_pairs"] <= r["true_pairs"] <= r["possible_pairs"], path)
        remaining = r["possible_pairs"] - r["guaranteed_pairs"]
        require(remaining <= r["tests"] <= 2 * remaining, path)
        if previous:
            require(r["true_pairs"] == previous["true_pairs"] and r["subjects"] == previous["subjects"], path)
            require(r["guaranteed_pairs"] >= previous["guaranteed_pairs"], path)
            require(r["possible_pairs"] <= previous["possible_pairs"] and r["tests"] <= previous["tests"], path)
        previous = r
