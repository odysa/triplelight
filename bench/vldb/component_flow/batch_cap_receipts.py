"""Archive and cross-check the reservation-profile analysis."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path

from .batch_cap_verify import panel
from .batch_receipts import ROOT, check, encode
from .validate import prove

TRACE = "batch-cap.jsonl.gz"
SUMMARY = "batch-cap-summary.json"


def summarize(lines):
    digest = hashlib.sha256()
    counts = Counter()
    reverse_size = Counter()
    fixed_price = Counter()
    status = Counter()
    outcomes = Counter()
    scans = Counter()
    limited = Counter()
    samples = []
    gap = Fraction(0)
    failure = None
    for line in lines:
        digest.update(line)
        family, key, data = json.loads(line)
        counts[family] += 1
        if family == "profile":
            reverse, greedy, pieces = data
            reverse_size[str(len(reverse) - len(greedy))] += 1
            fixed_price[str(pieces)] += 1
        elif family == "concentrated":
            _, ref, actual = data
            prove(not ref[2] and not actual[2], "unexpected support")
            scans["concentrated"] += 2
        elif family == "shifted":
            ref, actual, aligned, _ = data
            prove(not ref[2] and not actual[2] and not aligned[2], "unexpected support")
            scans["shifted"] += 3
            outcomes["alignment_optimal" if ref == aligned else "alignment_costlier"] += 1
        elif family == "widths":
            h, k, d = key
            chi, separated, upper, result = data
            if d == 1:
                status["no_additional_lanes"] += 1
            elif k == 1:
                status["one_posting"] += 1
            elif result is not None and k * k >= 2 * chi:
                status["sufficient_shift"] += 1
            else:
                status["outside_selected_regimes"] += 1
            gap = max(gap, Fraction(upper) - Fraction(separated))
            if result:
                (below, tied, above), floor = result
                limited.update(dict(below=below, tied=tied, above=above))
                if below and not failure:
                    failure = [h, k, d, chi, floor]
                prove(not below or k * k < 2 * chi, "sufficient inequality failed")
        elif family == "envelope":
            h, k = key
            curve, width, value = data
            prove(len(curve) == h and curve[width - 1] == value, "unmatched price")
            if h in (4, 8, 16) and k in (1, 2, 4, 8, 16):
                samples.append([h, k, width, value, curve[-1]])
        elif family == "unseen":
            trials, phases = data
            scans["uncertain_partitions"] += 8 * len(trials)
            scans["uncertain_phases"] += 8 * len(phases)
            scans["uncertain_optima"] += 8
        else:
            raise ValueError("unknown panel")

    return dict(
        schema=1,
        ordered_sha256=digest.hexdigest(),
        records=counts,
        reverse_minus_greedy_batches=reverse_size,
        largest_greedy_overlap=fixed_price,
        direct_bills=scans,
        shifted_cases=outcomes,
        regimes=status,
        composition_counts=limited,
        first_weaker_composition=failure,
        largest_width_bound_difference=gap,
        randomized_examples=samples,
    )


def experiment():
    for row in panel():
        yield encode(row)


def publish(root):
    root.mkdir(mode=0o700)
    with (root / TRACE).open("xb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as stream:
            for line in experiment():
                stream.write(line)
    with gzip.open(root / TRACE, "rb") as stream:
        summary = summarize(stream)
    (root / SUMMARY).write_bytes(encode(summary, False))
    return summary


def replay(root, full):
    with gzip.open(root / TRACE, "rb") as stream:
        report = summarize(check(stream, experiment()) if full else stream)
    prove((root / SUMMARY).read_bytes() == encode(report, False), "changed summary")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("write", "verify", "replay"))
    parser.add_argument("root", nargs="?", type=Path)
    args = parser.parse_args()
    if args.mode == "write":
        if args.root is None:
            parser.error("supply a new output directory")
        summary = publish(args.root)
    else:
        summary = replay(args.root or ROOT, args.mode == "replay")
    print(summary["ordered_sha256"], dict(summary["records"]))
