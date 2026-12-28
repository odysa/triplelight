"""Replay the anonymized positive-length reachability measurements offline."""

import argparse
from collections import defaultdict
import gzip
from hashlib import sha256
from itertools import product
from math import prod
from pathlib import Path
from statistics import median
from struct import Struct


ROOT = Path(__file__).resolve().parent
MODES = ("forward", "reverse", "degree", "independent", "CRJ", "deferred",
         "project-CRJ", "project-leap-CRJ", "project-forward", "empty-direct",
         "empty-forward", "empty-light")
LAYOUTS = "JMN"
M = len(MODES)
BLOCKS = 6
CASES = 384
SUPPLEMENT = 28
PANELS = 4 * (CASES + SUPPLEMENT)
JOBS = PANELS * M * len(LAYOUTS)
MAGIC = b"TLPROJ01"
START = len(MAGIC) + CASES
RECORD = Struct("<7I")
TIMES = START + PANELS * M * RECORD.size
SIZE = TIMES + 3 * JOBS * RECORD.size
PIN = "8b883504e14adb2fe7fc2d4d611774e9c4646f3a6cb3c3fff61f2986ebd1ab2a"
MASK = (1 << 64) - 1


def check(ok, message):
    if not ok:
        raise ValueError(message)


def mix(x):
    for shift, factor in ((30, 0xbf58476d1ce4e5b9), (27, 0x94d049bb133111eb)):
        x = (x ^ (x >> shift)) * factor & MASK
    return x ^ (x >> 31)


def perm(length, seed, stream, index):
    key = mix(mix(seed) ^ (stream << 56) ^ index)
    return sorted(range(length), key=lambda i: mix(i ^ key))


def local(case, policies, seed):
    """Alternating offsets within a row, with separate permutations per axis."""
    modes, phases, order, flips, layouts, rows = [
        perm(n, seed, stream, case)
        for stream, n in enumerate((M, M, policies, 2, 3, 6 * policies), 1)
    ]
    for i, row in enumerate(rows):
        block, digit = divmod(row, policies)
        layout, flip = divmod(block, 2)
        for pos in range(M):
            offset = (pos + 1) // 2 if pos % 2 else -(pos // 2)
            mode = modes[(i + offset) % M]
            j = phases[mode]
            yield (case, mode, order[(digit + j) % policies],
                   flips[(flip + j + j // policies) % 2], layouts[(layout + j) % 3])


def schedule(flags, seed):
    both = [i for i, flag in enumerate(flags) if flag]
    single = [i for i, flag in enumerate(flags) if not flag]
    single = [single[i] for i in perm(len(single), seed, 7, 0)]
    streams = [local(i, 2 + 2 * flag, seed) for i, flag in enumerate(flags)]
    result = []
    for wave in range(24 * M):
        roster = both + single[wave % 2::2]
        cases = [roster[i] for i in perm(len(roster), seed, 8, wave)]
        if result and result[-1][0] == cases[0]:
            cases[0], cases[1] = cases[1], cases[0]
        result.extend(next(streams[c]) for c in cases)
    check(len(result) == JOBS == len(set(result)), "incomplete schedule")
    return result


def passes(flags):
    warm = schedule(flags, 81901)
    first = schedule(flags, 81902)
    if warm[-1][0] == first[0][0]:
        first[0], first[1] = first[1], first[0]
    second = first[::-1]
    second[0], second[1] = second[1], second[0]
    return warm, first, second


def ordinal(c, m, policy, flip, layout):
    return (((c * 4 + policy) * 2 + flip) * 3 + layout) * M + m


def panels(flags):
    for c, b in enumerate(flags):
        for p, f in product(range(2 + 2 * b), range(2)):
            yield c, p, f


def validate_counter(rows, bridge):
    work = [r[0] for r in rows]
    opt = [r[-1] for r in rows]
    check(all(r[2] > 0 for r in rows), "missing scratch accounting")
    check(0 < opt[6] == opt[7] <= opt[4] == opt[5], "inconsistent oracle")
    for m in range(M):
        if 4 <= m <= 7:
            check(opt[m] <= work[m] <= 2 * opt[m], "competitive bound")
        else:
            check(opt[m] == 0, "unexpected oracle")
    check(work[6] == work[7] <= work[4] and work[5] <= work[4]
          and work[8] <= work[0], "work ordering")
    if bridge:
        check(rows[9:] == [(*rows[7][:-1], 0)] * 3, "fallback counters")
    else:
        check(work[9:] == [0] * 3, "shortcut events")


def counters(packet, flags):
    result = defaultdict(list)
    offset = START
    for case, policy, flip in panels(flags):
        rows = [RECORD.unpack_from(packet, offset + m * RECORD.size) for m in range(M)]
        offset += M * RECORD.size
        validate_counter(rows, flags[case])
        if flip:
            check(rows[0][0] == original[1][0] and rows[1][0] == original[0][0],
                  "transpose work")
        else:
            original = rows
        for m, row in enumerate(rows):
            result[policy // 2, m].append(row)
    check(offset == TIMES, "counter cardinality")
    return result


def observations(packet, flags):
    """Yield pass, scheduled job, and six process durations in recorded order."""
    offset = TIMES
    for t, order in enumerate(passes(flags)):
        for job in order:
            key, *elapsed = RECORD.unpack_from(packet, offset)
            offset += RECORD.size
            check(key == ordinal(*job), "assignment mismatch")
            check(min(elapsed) > 0, "nonpositive duration")
            yield t, job, elapsed
    check(offset == SIZE, "timing cardinality")


def decode(packet):
    check(len(packet) == SIZE, "packet length")
    check(packet.startswith(MAGIC), "packet version")
    flags = packet[len(MAGIC):START]
    check(set(flags) == {0, 1} and sum(flags) == SUPPLEMENT, "bridge eligibility")
    counts = counters(packet, flags)
    samples = defaultdict(lambda: [0] * BLOCKS)
    for t, job, elapsed in observations(packet, flags):
        if t:
            c, m, policy, _, layout = job
            row = samples[policy // 2, layout, m, c]
            for i, ns in enumerate(elapsed):
                row[i] += ns
    check(len(samples) == JOBS // 4, "missing clusters")
    check(all(min(row) > 0 for row in samples.values()), "empty cluster")
    return flags, counts, samples


def statistics(values):
    ordered = sorted(values)
    return [sum(ordered), *(ordered[(len(ordered) * p - 1) // 100] for p in (50, 95, 99))]


def series(samples, cases, g, j, m):
    # Input totals contain both measured passes and all four panels.
    by_case = [samples[g, j, m, c] for c in cases]
    blocks = [list(col) for col in zip(*by_case, strict=True)]
    return by_case, blocks, [statistics(b) for b in blocks]


def comparison(x, y):
    ratios = [[a / b for a, b in zip(u, v, strict=True)]
              for u, v in zip(x[2], y[2], strict=True)]
    means = [prod(col) ** (1 / BLOCKS) for col in zip(*ratios, strict=True)]
    totals = [v[0] for v in ratios]
    losses = sum(median(a - b for a, b in zip(u, v, strict=True)) > 0
                 for u, v in zip(x[0], y[0], strict=True))
    penalties = [sum(max(0, a - b) for a, b in zip(u, v, strict=True)) / sum(v)
                 for u, v in zip(x[1], y[1], strict=True)]
    return [*means, min(totals), max(totals), sum(v > 1 for v in totals), losses,
            sum(penalties) / BLOCKS, int(means[0] < 1 and means[2] <= 1.05)]


def tsv(rows):
    def show(value):
        return f"{value:.8f}" if isinstance(value, float) else str(value)
    return "".join("\t".join(map(show, row)) + "\n" for row in rows).encode("ascii")


def count_summary(counts):
    rows = [("group", "mode", "panels", "counter", "sum", "p50", "p95", "p99", "max")]
    for (g, m), observations in sorted(counts.items()):
        key = ("supplement" if g else "primary", m, len(observations))
        names = ("work", "calls", "peak", "reads", "labels", "degrees", "opt")
        for name, values in zip(names, zip(*observations, strict=True), strict=True):
            if name == "opt" and not 4 <= m <= 7:
                continue
            total, *tails = statistics(values)
            rows.append((*key, name, "-" if name == "peak" else total, *tails, max(values)))
        if 4 <= m <= 7:
            ratios = [row[0] / row[-1] for row in observations]
            rows.append((*key, "work/opt", "-", *statistics(ratios)[1:], max(ratios)))
    return tsv(rows)


def tables(flags, counts, samples):
    index = ["group", "layout", "mode", "name", "cases"]
    ns = ["total_ns", "p50_ns", "p95_ns", "p99_ns"]
    stats = [index + ns]
    blocks = [index + ["block"] + ns]
    contrasts = [index + ["ref_layout", "ref_mode", "total", "p50", "p95", "p99",
                           "min_total", "max_total", "slower_blocks", "slower_cases",
                           "penalty", "within_limits"]]
    screen = [contrasts[0]]
    for g, group in enumerate(("primary", "supplement")):
        cases = [i for i, b in enumerate(flags) if b or not g]
        values = {(j, m): series(samples, cases, g, j, m)
                  for j, m in product(range(3), range(M))}
        for (j, m), x in values.items():
            key = [group, LAYOUTS[j], m, MODES[m], len(cases)]
            for i, row in enumerate(x[2]):
                blocks.append(key + [i] + [n / 2 for n in row])
            stats.append(key + [median(col) / 2 for col in zip(*x[2], strict=True)])
            refs = [(j, a) for a in range(M) if a != m]
            if j:
                refs.append((0, m))
            for k, a in refs:
                row = key + [LAYOUTS[k], a] + comparison(x, values[k, a])
                contrasts.append(row)
                if a == 4 and m == (7 if g else 11):
                    screen.append(row)
    check(len(screen) == 7, "screen cardinality")
    return {"counters.tsv": count_summary(counts), "blocks.tsv": tsv(blocks),
            "modes.tsv": tsv(stats), "contrasts.tsv": tsv(contrasts), "screen.tsv": tsv(screen)}


def verify(packet):
    check(sha256(packet).hexdigest() == PIN, "packet digest")
    return decode(packet)


def corruption_tests(packet):
    def reject(data, why, reader=decode):
        try:
            reader(data)
        except ValueError as exc:
            if str(exc) == why:
                return
            raise
        raise ValueError(f"accepted corrupt input ({why})")

    reject(packet[:-1], "packet length")
    altered = bytearray(packet)
    altered[-1] ^= 1
    reject(altered, "packet digest", verify)
    altered = bytearray(packet)
    altered[len(MAGIC)] = 2
    reject(altered, "bridge eligibility")
    altered = bytearray(packet)
    altered[START + 4 * RECORD.size + 24] ^= 1
    reject(altered, "inconsistent oracle")
    altered = bytearray(packet)
    pos = START + 4 * RECORD.size
    altered[pos:pos + 4] = bytes(4)
    reject(altered, "competitive bound")
    altered = bytearray(packet)
    altered[START] ^= 1
    reject(altered, "transpose work")
    altered = bytearray(packet)
    altered[TIMES] ^= 1
    reject(altered, "assignment mismatch")
    altered = bytearray(packet)
    altered[TIMES + 4:TIMES + 8] = bytes(4)
    reject(altered, "nonpositive duration")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="also exercise corruption tests")
    parser.add_argument("--output", type=Path, help="write regenerated tables to a new directory")
    args = parser.parse_args()
    with gzip.open(ROOT / "receipts.gz", "rb") as stream:
        packet = stream.read(SIZE + 1)
    result = tables(*verify(packet))
    if args.self_test:
        corruption_tests(packet)
        print("Eight corruption checks passed")
    if args.output:
        args.output.mkdir()
        for name, body in result.items():
            (args.output / name).write_bytes(body)
    for name, body in result.items():
        check(body == (ROOT / name).read_bytes(), f"table mismatch in {name}")
    print(f"{JOBS * 3 * BLOCKS:,} timings checked, {JOBS * 2 * BLOCKS:,} scored")
    print(result["screen.tsv"].decode("ascii"), end="")


if __name__ == "__main__":
    main()
