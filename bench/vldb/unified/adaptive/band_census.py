"""Independent target-union census using real ID sets, without the Rust histogram."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import struct

import panel


def mix(value):
    mask = (1 << 64) - 1
    value = (value + 0x9e3779b97f4a7c15) & mask
    value = ((value ^ (value >> 30)) * 0xbf58476d1ce4e5b9) & mask
    value = ((value ^ (value >> 27)) * 0x94d049bb133111eb) & mask
    return value ^ (value >> 31)


def packed(n, highest):
    assert n >= 0 and highest >= 0
    return 5 + 8 * ((n * highest.bit_length() + 63) // 64)


def profile(predicate, by_row, visits):
    subjects = sorted(by_row)
    objects = sorted(set().union(*map(set, by_row.values())))
    r, c = len(subjects), len(objects)
    n = sum(map(len, by_row.values()))
    blocks = (n + 63) // 64
    candidates = []
    for bits in range(min(10, (r-1).bit_length()) + 1):
        stride = 1 << bits
        groups = (r + stride-1) // stride
        slots = distinct = reverse = scans = 0
        for i in range(0, r, stride):
            union = set()
            first = slots
            volume = 0
            for subject in subjects[i:i+stride]:
                ids = by_row[subject]
                union.update(ids)
                slots += len(ids)
                volume += visits[0, predicate, subject]
            reverse += sum(visits[1, predicate, obj] for obj in union)
            distinct += len(union)
            scans += volume * ((slots + 63) // 64 - first // 64)
        assert slots == n
        size = (2 + packed(groups, n-groups) + packed(groups, distinct-groups)
                + packed(c, distinct-c) + packed(distinct, c-1) + packed(distinct, groups-1)
                + packed(blocks, distinct) + 8 * blocks * (bits+1))
        probe = 4 + ((distinct+groups-1) // groups).bit_length() + 2 * blocks.bit_length()
        bill = (size * 32 + distinct * 8 + scans * ((bits+1) * 12 + 16)
                + reverse * probe * 28)
        candidates.append(dict(bits=bits, forward_blocks=scans, reverse_bands=reverse,
                               distinct=distinct, matrix_bytes=size, forecast=bill))
    overhead = 12 + sum(8 + packed(len(a), a[-1] - a[0] - len(a) + 1)
                        for a in [subjects, objects])
    return dict(predicate=predicate, rows=r, columns=c, edges=n, partition_bytes=overhead,
                bands=min(candidates, key=lambda x: x["matrix_bytes"]),
                balanced=min(candidates, key=lambda x: x["forecast"]), widths=candidates)


def measure(root, case):
    source, meta = panel.training(root / ("l4-pilot-" + case))
    triples = source.read_bytes()
    partitions = defaultdict(lambda: defaultdict(list))
    for s, p, o in struct.iter_unpack("<QQQ", triples):
        partitions[p][s].append(o)
    visits = Counter()
    for i in range(4096):
        x = mix(0x154837+i)
        slot = mix(x % 8) if i % 4 == 0 else x
        s, p, o = struct.unpack_from("<QQQ", triples, 24 * (slot % meta["rows"]))
        visits[0, p, s] += 1
        visits[1, p, o] += 1
    parts = [profile(p, partitions[p], visits) for p in sorted(partitions)]
    totals = {arm: 28 + sum(p["partition_bytes"] + p[arm]["matrix_bytes"] for p in parts)
              for arm in ["bands", "balanced"]}
    return dict(dump_sha256=meta["dump_sha256"], parts=parts, totals=totals)


def verify(observed, ledger):
    reference = {(r["data"], r["arm"]): r["bytes"] for r in panel.replay(ledger)}
    with ledger.open() as f:
        data = json.loads(f.readline())["data"]
    for case, record in observed.items():
        panel.require(record["dump_sha256"] == data[case]["dump_sha256"], "input mismatch")
        for arm, n in record["totals"].items():
            panel.require(n == reference[case, arm], "price mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--input", type=Path, required=True)
    args = parser.parse_args()
    data = {case: measure(args.input, case) for case in ["ontology", "citations"]}
    verify(data, args.ledger)
    with args.output.open("x") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()

