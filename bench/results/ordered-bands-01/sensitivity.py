"""Additional checks that keep the two clocks in each reversal pair together."""

from fractions import Fraction
from itertools import combinations, product
from math import prod
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import evidence
import replay


SCOPES = ("nonuniform_declined", "nonuniform")
MIRRORS = range(30)


def clocks(results, group, api, sweep, contrast):
    rows = [r for r in results["blocks"] if
            (r["subset"], r["api"], r["sweep"], r["pair"]) == (group, api, sweep, contrast)]
    replay.check([r["block"] for r in rows] == list(replay.BLOCKS), "absent block")
    return [Fraction(r["candidate_ns"], r["control_ns"]) for r in rows]


def paired(values):
    replay.check(len(values) == 60, "wrong block count")
    return [v * w for v, w in zip(values[::2], values[1::2], strict=True)]


def reversal_counts(values, sham):
    """How often a paired contrast lies beyond the same two blocks' sham span."""
    short, long, within = 0, 0, 0
    for v, s in zip(paired(values), paired(sham), strict=True):
        if v < min(s, 1 / s):
            short += 1
        elif v > max(s, 1 / s):
            long += 1
        else:
            within += 1
    return short, long, within


def balanced_extrema(sham):
    """Find both exact endpoints over 1,180,980 balanced T/S denominator schedules."""
    # Switching pair i from T to S multiplies the sixty-block product by this factor.
    factor = paired([1 / v for v in sham])
    by_shift = {}
    for shift in range(5):
        for lead in replay.APIS:
            members = [i for i in MIRRORS if i % 5 == shift and evidence.layout(2 * i)[0] == lead]
            replay.check(len(members) == 3, "unexpected lead split")
            by_shift[shift, lead] = sorted(members, key=factor.__getitem__)

    # Each shift must choose three S pairs, split 1:2 or 2:1 across the leading APIs.
    # Two or three shifts choose the larger Rust quota. At a fixed quota the
    # product increases with each individual switch factor, so sorting suffices.
    endpoints = []
    for size in (2, 3):
        for more_rust in combinations(range(5), size):
            low, high = [], []
            for (shift, lead), order in by_shift.items():
                n = 2 if (shift in more_rust) == (lead == "ids") else 1
                low.extend(order[:n])
                high.extend(order[-n:])
            for selected in (low, high):
                replay.check(len(set(selected)) == 15, "unbalanced switches")
                endpoints.append((prod(factor[i] for i in selected), tuple(sorted(selected))))
    return min(endpoints)[1], max(endpoints)[1]


def measure(results):
    for subset, (api, sweep) in product(SCOPES, replay.CELLS):
        def get(pair):
            return clocks(results, subset, api, sweep, pair)

        sham = get("ST")
        low, high = balanced_extrema(sham)
        replay.check(set(low).isdisjoint(high), "complementary extrema")
        for arm in "BDZ":
            t, s = get(arm + "T"), get(arm + "S")

            def estimate(indices):
                return replay.mean(s[b] if b // 2 in indices else t[b] for b in replay.BLOCKS)

            yield dict(api=api, sweep=sweep, subset=subset, arm=arm,
                       over_t=replay.mean(t), over_s=replay.mean(s),
                       low=estimate(low), high=estimate(high),
                       lower_s=",".join(map(str, low)), upper_s=",".join(map(str, high)))


def primary_sensitivity(results):
    for scope, pair in (("nonuniform_declined", "BT"), ("nonuniform", "DB")):
        for api, sweep in replay.CELLS:
            values = clocks(results, scope, api, sweep, pair)
            sham = clocks(results, scope, api, sweep, "ST")
            low, high, within = reversal_counts(values, sham)
            ratios = paired(values)
            worse = sum(x > 1 for x in ratios)
            faster = sum(x < 1 for x in ratios)
            yield dict(api=api, sweep=sweep, pair=pair, subset=scope,
                       faster=faster, slower=worse, tied=30 - worse - faster,
                       below=low, above=high, inside=within)


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, default=evidence.SOURCE)
    parser.add_argument("--out", type=Path, required=True, help="New directory for the two tables.")
    args = parser.parse_args()
    _, results = replay.run(args.source)
    for folder in (evidence.MEASUREMENTS, args.source):
        replay.check(not args.out.resolve().is_relative_to(folder.resolve()), "separate output")
    tables = {"balance": list(measure(results)), "paired": list(primary_sensitivity(results))}
    args.out.mkdir(mode=0o700)
    for name, rows in tables.items():
        with (args.out / (name + ".tsv")).open("xb") as fp:
            fp.write(replay.serialized(rows))


if __name__ == "__main__":
    main()
