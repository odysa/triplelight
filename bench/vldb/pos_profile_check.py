#!/usr/bin/env python3
"""Check capped profile tags and gains using independently verified POS menus."""

import argparse
from collections import defaultdict
import csv
from pathlib import Path
from statistics import median
import struct
import sys

if __package__:
    from .pos_pareto import RATES, best, load, records
    from .verify_frames import check, crc32c
else:
    from pos_pareto import RATES, best, load, records
    from verify_frames import check, crc32c


TAGS = dict(inline=0, whole=1, prefix=254, suffix=255, slice=2, merged=3)


def expected_crc(block, menu, rate):
    levels = [best((action for action in menu if action.calls <= k), rate) for k in range(3)]
    a, b, c = (action.cost(rate) for action in levels)
    tags = [TAGS[action.kind] for action in levels]
    return crc32c(struct.pack("<QQ3BI13x", a - b, b - c, *tags, block))


def summarize(samples, timings):
    rates = (*RATES, 2**32 - 1)
    seen = set()
    groups = defaultdict(list)
    for row in timings:
        key = row["suite"], row["codec"]
        block, rate = int(row["block"]), int(row["rate"])
        identity = *key, block, rate
        check(identity not in seen and rate in rates and key in samples and block in samples[key],
              "missing or duplicate menu")
        seen.add(identity)
        expected = expected_crc(block, samples[key][block], rate)
        check(expected == int(row["profile_crc32c"]), f"wrong gains or tie-breaking at {identity}")
        for letter in "abcd":
            reference, candidate = (int(row[f"{method}_{letter}"]) for method in ("full", "measure"))
            check(min(reference, candidate) > 0, "invalid duration")
            groups[key, rate].append((reference, candidate))
    check(len(seen) == len(rates) * sum(map(len, samples.values())), "incomplete comparison")
    for ((suite, codec), rate), pairs in sorted(groups.items()):
        n = len(pairs)
        reference, candidate = (sum(column) / n for column in zip(*pairs))
        yield (suite, codec, rate, n, round(reference, 2), round(candidate, 2),
               round(median(100 * (b / a - 1) for a, b in pairs), 2), sum(b < a for a, b in pairs))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("menus", type=Path)
    parser.add_argument("timings", type=Path)
    args = parser.parse_args()
    table = list(summarize(load(args.menus), records(args.timings)))
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(["suite", "codec", "rate", "pairs", "full_mean_ns", "measure_mean_ns",
                  "median_paired_percent", "wins"])
    out.writerows(table)


if __name__ == "__main__":
    main()
