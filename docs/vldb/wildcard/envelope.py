"""Exact extremal bounds from projected OPTIONAL masses and predicate cardinalities."""

import argparse
from collections import Counter
from pathlib import Path

from . import model, packet, review
from ..cardinality import java
from ..output_limits import costs
from factor_diagnostic import encoded, write
from factor_scope import require
from prepare import digest


def endpoints(suffix):
    """Pairs give the continuation mass of an absent or a bound first child."""
    model.counts(suffix)
    require(len(suffix) in (1, 2))
    if len(suffix) == 1:
        n = max(1, suffix[0])
        return (n, 1), (n, n), (n, n)
    m, n = suffix[0], max(1, suffix[1])
    if not m:
        return ((n, n),) * 3
    return (m, 1), (m * n, n), (m + n - 1, m + n - 1)


def optimize(cells, tails):
    """Transform each support bit into a choice between two extremal orientations."""
    model.counts(cells)
    require(tails and len(cells) == 1 << len(tails))
    baseline, sums = list(cells), list(cells)
    for i, suffix in enumerate(tails):
        low, first, second = endpoints(suffix)
        baseline = [a * low[0] + b * low[1] for a, b in zip(baseline[::2], baseline[1::2], strict=True)]
        bit = 1 << i
        for mask in range(len(cells)):
            if mask & bit:
                continue
            present = mask | bit
            absent, active = sums[mask], sums[present]
            sums[mask] = absent * first[0] + active * first[1]
            sums[present] = absent * second[0] + active * second[1]
    choice = max(range(len(sums)), key=sums.__getitem__)
    return baseline[0], sums[choice], choice


def measure(cases):
    outcome, bands, signatures = Counter(), Counter(), []
    for prior, tails in cases:
        low, high, endpoint = optimize(prior["cells"], tails)
        previous = prior["upper"]
        require(low == prior["lower"] and low <= high <= previous)
        outcome["assigned"] += 1
        outcome["improved" if high < previous else "unchanged"] += 1
        outcome["now_exact"] += low == high
        outcome["new_exact"] += low == high < previous
        outcome["new_within_rows"] += high <= costs.ROWS < previous
        outcome["new_within_u64"] += high < 1 << 64 <= previous
        if high < previous:
            require(high > 0)
            # Integer ratio rounded down in thousandths. No floating-point reduction.
            bands[(high.bit_length(), previous.bit_length(), previous * 1000 // high)] += 1
        signatures.append([low, previous, high, endpoint])
    return dict(outcomes=outcome, improvements=[[a, b, ratio, n] for (a, b, ratio), n in sorted(bands.items())],
                signature=digest(encoded(signatures)))


def report(checkout, private):
    receipt, estimates = review.load(checkout, private)
    probes = packet.inputs(checkout)
    raw = (private / "scan.out").read_bytes()
    require(digest(raw) == receipt["raw"])
    _, rows = java.unpack(raw, len(probes.queries), "scan")
    vector = [r["rows"] for r in rows]
    require(digest(encoded(vector)) == receipt["vector"] and probes.checked(vector) == estimates)
    readings = measure((estimates[lane.key], [[vector[i] for i in group] for group in lane.tails])
                       for lane in probes.entries)
    return dict(raw=receipt["raw"], vector=receipt["vector"], **readings)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("checkout", "private", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    write(args.output, report(args.checkout, args.private))
