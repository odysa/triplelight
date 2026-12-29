"""Paired summaries. Inputs are validated sample and worker dictionaries in dispatch order."""

import csv
import io
from fractions import Fraction
from itertools import product
from math import isqrt, prod
from typing import NamedTuple

SCALES = ("small", "large")
APIS = ("ids", "http")


class Design(NamedTuple):
    arms: str
    pairs: tuple[str, ...]
    primary: str
    interaction: tuple[str, str]


DESIGNS = {
    "count": Design("WFMU", ("UM", "UF", "UW", "MF", "MW", "FW"), "mixed", ("grouped", "blocked")),
    "visible": Design(
        "VFMU", ("VU", "VF", "VM", "UM", "UF", "MF"), "blocked", ("blocked", "grouped")
    ),
}

BLOCKS = range(8)
LEVELS = ("grouped", "blocked", "resolved")
COUNTS = {"synthetic": 24, "equal": 4, "mixed": 4, "blocked": 8, "resolved": 8, "cargo": 3}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def tsv(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, list(rows[0]), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("ascii")


def gm(series):
    """Round the exact geometric mean to five decimal places, ties to even."""
    n = len(series)
    check(n in (2, 4, 8), "unexpected pairing")
    value = prod(series)
    scaled = value.numerator * 100000**n
    denominator = value.denominator
    floor = scaled // denominator
    for _ in range(n.bit_length() - 1):
        floor = isqrt(floor)
    delta = scaled * 2**n - (2 * floor + 1) ** n * denominator
    return (floor + int(delta > 0 or (delta == 0 and floor % 2))) / 100000


def columns(series):
    return {f"block{i}": round(float(q), 5) for i, q in enumerate(series)}


def quantiles(values, suffix):
    ranked = sorted(values)
    return {f"p{p}_{suffix}": ranked[(len(values) * p - 1) // 100] for p in (50, 95, 99)}


def index(rows, fields):
    result = {tuple(r[k] for k in fields): r for r in rows}
    check(len(result) == len(rows), "duplicate observations")
    return result


def interaction(history, design):
    x, y = design.pairs[0]
    numerator, denominator = design.interaction
    # All three orderings share a solution bag. Only grouped and blocked share ordered bytes.
    cells = {}
    for row in history:
        point = tuple(row[key] for key in ("scale", "api", "sweep", "profile", "mask"))
        cells.setdefault(point, []).append(row)
    check(len(cells) == 72, "missing interaction cells")
    for (scale, api, sweep, profile, mask), rows in cells.items():
        r = index(rows, ("ordering", "arm", "block"))
        check(len(r) == 96, "interaction coverage")
        levels = {k: [Fraction(r[k, x, b]["ns"], r[k, y, b]["ns"]) for b in BLOCKS] for k in LEVELS}
        paired = [levels[numerator][b] / levels[denominator][b] for b in BLOCKS]
        yield dict(
            scale=scale,
            api=api,
            sweep=sweep,
            profile=profile,
            mask=mask,
            **{k: gm(v) for k, v in levels.items()},
            gm_interaction=gm(paired),
            below_one=sum(q < 1 for q in paired),
            **columns(paired),
        )


def latency(point, arm, ns, rss):
    return dict(
        **point,
        arm=arm,
        n=len(ns),
        total_ns=sum(ns),
        max_ns=max(ns),
        **quantiles(ns, "ns"),
        serial_qps=round(10**9 * len(ns) / sum(ns), 2),
        rss_n=len(rss),
        **{"rss_" + k: v for k, v in quantiles(rss, "bytes").items()},
        whole_worker_peak_bytes=max(rss),
    )


def contrast(point, pair, series, rss, positions, tables):
    x, y = pair
    ratios, tails, peaks = [], [], []
    splits = {True: [], False: []}
    details = {}
    for b in BLOCKS:
        a, c = series[x][b], series[y][b]
        check(list(a) == list(c), "unmatched request order")
        earlier = positions[x][b] < positions[y][b]
        ratios.append(Fraction(sum(a.values()), sum(c.values())))
        splits[earlier].append(ratios[-1])
        # Each block has 3 to 24 cases. Its nearest-rank p99 is exactly its maximum.
        tails.append(Fraction(max(a.values()), max(c.values())))
        peaks.append(Fraction(rss[x][b], rss[y][b]))
        if point["subset"] in ("synthetic", "cargo"):
            for key, ns in a.items():
                q = Fraction(ns, c[key])
                details.setdefault(key, []).append(q)
                if q > 1:
                    tables["losses"].append(
                        dict(
                            **point,
                            pair=pair,
                            block=b,
                            key=key,
                            candidate_earlier=int(earlier),
                            candidate_ns=ns,
                            control_ns=c[key],
                            ratio=round(float(q), 5),
                        )
                    )
    check(len(splits[True]) == len(splits[False]) == 4, "position imbalance")
    tables["ratios"].append(
        dict(
            **point,
            pair=pair,
            paired_blocks=8,
            gm=gm(ratios),
            gm_p99=gm(tails),
            gm_worker_rss=gm(peaks),
            faster=sum(q < 1 for q in ratios),
            slower=sum(q > 1 for q in ratios),
            gm_earlier=gm(splits[True]),
            gm_later=gm(splits[False]),
            **{f"pair{i}": gm(ratios[2 * i : 2 * i + 2]) for i in range(4)},
        )
    )
    for key, qs in details.items():
        tables["keys"].append(
            dict(
                **point,
                pair=pair,
                key=key,
                gm=gm(qs),
                slower=sum(q > 1 for q in qs),
                slower_all_pairs=int(
                    all(a * b > 1 for a, b in zip(qs[::2], qs[1::2], strict=True))
                ),
                **columns(qs),
            )
        )


def reduce(history, workers, study="count"):
    """One complete timed campaign only. Never pool campaigns, APIs, passes or scales."""
    check(len(history) == 6912 and len(workers) == 128, "timed sample count")
    design = DESIGNS[study]
    arms = design.arms
    check({w["arm"] for w in workers} == {r["arm"] for r in history} == set(arms), "study arms")
    check(all(type(r["block"]) is int and r["block"] in BLOCKS for r in history), "timed blocks")
    workers_by_id = index(workers, ("scale", "api", "arm", "block"))
    tables = dict(
        interaction=list(interaction(history, design)), latency=[], ratios=[], keys=[], losses=[]
    )
    series = {}
    for r in history:
        scope = (r["scale"], r["api"], r["sweep"])
        labels = ("cargo",) if r["profile"] == "cargo" else ("synthetic", r["category"])
        for label in labels:
            group = series.setdefault((*scope, label), {k: [{} for _ in BLOCKS] for k in arms})
            block = group[r["arm"]][r["block"]]
            check(r["key"] not in block and r["ns"] > 0, "duplicate or invalid timing")
            block[r["key"]] = r["ns"]

    for scale, api, sweep in product(SCALES, APIS, (0, 1)):
        assigned = {a: [workers_by_id[scale, api, a, b] for b in BLOCKS] for a in arms}
        rss = {a: [w["peak_bytes"] for w in assigned[a]] for a in arms}
        pos = {a: [w["position"] for w in assigned[a]] for a in arms}
        for subset, count in COUNTS.items():
            point = dict(scale=scale, api=api, sweep=sweep, subset=subset)
            samples = series[scale, api, sweep, subset]
            for arm, blocks in samples.items():
                check(
                    all(len(b) == count and b.keys() == blocks[0].keys() for b in blocks),
                    "coverage",
                )
                times = [v for block in blocks for v in block.values()]
                tables["latency"].append(latency(point, arm, times, rss[arm]))
            for pair in design.pairs:
                contrast(point, pair, samples, rss, pos, tables)

    primary = [
        r
        for r in tables["ratios"]
        if r["scale"] == "large" and r["subset"] == design.primary and r["pair"] == design.pairs[0]
    ]
    check(len(primary) == 4, "primary comparison coverage")
    summary = dict(
        primary=primary,
        all_contrast_losses=len(tables["losses"]),
        responses=len(history),
        workers=len(workers),
        rows=sum(x["rows"] for x in history),
        body_bytes=sum(x["body_bytes"] for x in history),
    )
    return tables, summary
