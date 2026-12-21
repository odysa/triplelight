"""Verify the sums and products of independently counted OPTIONAL components."""

import argparse
from collections import Counter
from math import isqrt
from pathlib import Path

from factor_compressed_receipts import read
from factor_compressed_trials import TIERS
from factor_diagnostic import write
from factor_hdt_capture import choose
from factor_hdt_oracle import BYTE_LIMIT, ROW_LIMIT
from factor_hdt_verified import replies
from factor_scope import RECEIPTS, digest, labels, parse, require


def pair(leaves, count):
    """Recover the unordered pair privately, with exact integer operations."""
    require(type(leaves) is int and type(count) is int and leaves >= 0 and count >= 0)
    disc = leaves * leaves - 4 * count
    if disc < 0:
        return None
    gap = isqrt(disc)
    if gap * gap != disc or (leaves - gap) % 2:
        return None
    a, b = (leaves - gap) // 2, (leaves + gap) // 2
    require(0 <= a <= b and a + b == leaves and a * b == count)
    return a, b


def contribution(connected, row):
    result = Counter(connected=int(connected), disconnected=int(not connected))
    if row["status"] != "ok":
        result["unavailable"] += 1
        return result
    size = row["count"]
    leaves = row["counters"]["leaves"]
    n = row["counters"]["components"]
    if n != (1 if connected else 2):
        result["unexpected_components"] += 1
        return result
    if connected:
        if leaves != size:
            result["inconsistent_length"] += 1
            return result
    else:
        roots = pair(leaves, size)
        if roots is None:
            result["inconsistent_product"] += 1
            return result
        short, long = roots
        result["empty_component"] += int(short == 0)
        result["both_fit_but_product_exceeds"] += int(long <= ROW_LIMIT < size)
        result["component_exceeds"] += int(long > ROW_LIMIT)
        result["larger_than_sum"] += int(size > leaves)
    result.update(checked=1, output_rows=size, component_rows=leaves,
                  above_row_limit=int(size > ROW_LIMIT), above_u64=int(size >= 1 << 64))
    return result


def reduce(checkout, receipts, private, report):
    jobs = list(choose(checkout, receipts))
    records, source = replies(private, jobs)
    require(source == read(report)["private"])
    return dict(reference=digest(report.read_bytes()), **audit(jobs, records, receipts))


def audit(jobs, records, receipts):
    raw = receipts / "sweep7-ids.json"
    require(digest(raw.read_bytes()) == RECEIPTS["sweep7-ids.json"])
    limits = read(raw)["limits"]
    require(limits["max_rows"] == ROW_LIMIT and limits["max_bytes"] == BYTE_LIMIT)
    tiers = {name: Counter() for name in TIERS}
    for item in jobs:
        tags = labels(*parse(item.query))
        require("eligible" in tags)
        tiers[item.tier].update(contribution("optional-product" not in tags, records[item.query]))
    for group in tiers.values():
        require(group["connected"] + group["disconnected"] == group["checked"] + group["unavailable"]
                + group["unexpected_components"] + group["inconsistent_length"] + group["inconsistent_product"])
    return dict(row_limit=ROW_LIMIT,
                byte_limit=BYTE_LIMIT, groups=tiers)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("queries", "receipts", "private", "report", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, reduce(args.queries, args.receipts, args.private, args.report))
