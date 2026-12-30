"""Recalculate all historical cost summaries from a projection without term IDs."""

from collections import defaultdict
from fractions import Fraction

from projection import NEGATIVES, REGIONS, UNITS, tsv

FOOTPRINT = (
    "scope mode op unit n seg_sum coarse_sum seg_min seg_p50 seg_p95 seg_max "
    "coarse_min coarse_p50 coarse_p95 coarse_max pooled_x min_x p50_x p95_x max_x "
    "smaller equal larger worst_frame worst_request worst_op"
).split()
FRAME = (
    "i p mode tier cohort n g requests negative matches failed seg_bytes coarse_bytes "
    "max_coarse_bytes max_coarse_4k max_coarse_16k larger_bytes prepared_bytes"
).split()


def quantiles(vals):
    ordered = sorted(vals)
    return [
        ordered[0],
        ordered[(50 * len(vals) + 99) // 100 - 1],
        ordered[(95 * len(vals) + 99) // 100 - 1],
        ordered[-1],
    ]


def metric(requests, unit):
    left = [arms["seg"][unit] for i, j, k, arms in requests]
    right = [arms["coarse"][unit] for i, j, k, arms in requests]
    factors = [Fraction(y, x) for x, y in zip(left, right, strict=True)]
    peak = max(range(len(factors)), key=factors.__getitem__)
    pooled = Fraction(sum(right), sum(left))
    ratios = [format(float(x), ".6f") for x in [pooled, *quantiles(factors)]]
    return [
        len(left),
        sum(left),
        sum(right),
        *quantiles(left),
        *quantiles(right),
        *ratios,
        sum(x < 1 for x in factors),
        sum(x == 1 for x in factors),
        sum(x > 1 for x in factors),
        *requests[peak][:3],
    ]


def regions(requests, role):
    costs = [arms[role] for i, j, k, arms in requests]
    payload = [sum(c[z] for z in REGIONS[2:]) for c in costs]
    return [
        role,
        len(costs),
        sum(c["bytes"] for c in costs),
        sum(payload),
        max(payload),
        *(sum(c[k] for c in costs) for k in REGIONS),
    ]


def frame(f, prep, requests, tier):
    paired = [arms for i, j, k, arms in requests]
    n = len(paired)
    return [
        f["i"],
        f["p"],
        f["mode"],
        tier(f),
        f["cohort"],
        f["n"],
        f["g"],
        n,
        sum(k in NEGATIVES for _, _, k, _ in requests),
        n,
        0,
        *(sum(a[tag]["bytes"] for a in paired) for tag in ("seg", "coarse")),
        *(max(a["coarse"][k] for a in paired) for k in ("bytes", "4096", "16384")),
        sum(a["coarse"]["bytes"] > a["seg"]["bytes"] for a in paired),
        prep["bytes"],
    ]


def summarize(frames, tier):
    history = defaultdict(list)
    contrast = defaultdict(list)
    summary = [FRAME]
    for f, prep, requests in frames:
        summary.append(frame(f, prep, requests, tier))
        mode = f["mode"]
        cohort = "sample" if f["cohort"] == "sample" else "stress"
        for r in requests:
            op = r[2]
            for key in [
                ("all", "*", "*"),
                ("all", mode, "*"),
                ("all", mode, op),
                (cohort, mode, "*"),
            ]:
                history[key].append(r)
            contrast[cohort, "*", "*"].append(r)
            contrast["all", "*", op].append(r)
            if op in NEGATIVES:
                contrast["negative", "*", "*"].append(r)
                contrast["negative", mode, "*"].append(r)

    def table(groups):
        return tsv(
            [FOOTPRINT]
            + [
                [*key, u, *metric(items, u)]
                for key, items in sorted(groups.items())
                for u in UNITS
            ]
        )

    regional = [
        [
            "scope",
            "mode",
            "op",
            "role",
            "requests",
            "bytes",
            "payload",
            "max_payload",
            *REGIONS,
        ]
    ]
    regional.extend(
        [*key, *regions(items, role)]
        for key, items in sorted(history.items())
        for role in ("seg", "coarse")
    )
    return {
        "footprints.tsv": table(history),
        "regions.tsv": tsv(regional),
        "frames.tsv": tsv(summary),
        "by_frame.tsv": tsv([[r[0], *r[2:]] for r in summary]),
        "contrasts.tsv": table(contrast),
    }
