"""Rebuild registered contrasts from anonymous, matched schedules and validated clocks.

The ranking, contrast and screen reducers follow the measured metrics.py. The entry
point groups normalized rows and separates libm reproducibility from raw observations.
"""

from collections import defaultdict
import csv
from decimal import Decimal, localcontext
from functools import lru_cache
import io
import hashlib
import math

from records import require, SWEEPS

MODES = ("stock", "offsets", "scalar", "fold", "group", "cuts", "both", "sham")
PAIRS = [
    ["both", "stock"],
    ["both", "offsets"],
    ["both", "scalar"],
    ["offsets", "stock"],
    ["scalar", "offsets"],
    ["sham", "scalar"],
    ["fold", "scalar"],
    ["group", "scalar"],
    ["cuts", "scalar"],
    ["group", "fold"],
    ["both", "group"],
    ["both", "cuts"],
]
FOCUS = {"counts": (165,), "mini": (22, 16)}


@lru_cache(maxsize=8192)
def logged(n):
    return float(Decimal(n).ln())


def geometric_mean(ratios):
    """Use the registered binary64 log, compensated sum, division and exp evaluation order."""
    with localcontext() as ctx:
        ctx.prec = 52
        terms = [logged(n) for n in ratios]
        return float(Decimal(math.fsum(terms) / len(terms)).exp())


RULE = {
    "primary": ["both/stock", "both/offsets", "both/scalar"],
    "target": 0.98,
    "tail_watch": 1.10,
    "sham_watch": [0.98, 1.02],
}
BLOCKS = 8


def ranks(data):
    ordered = sorted(data)
    return {f"p{k}": ordered[(len(data) * k + 99) // 100 - 1] for k in (50, 95, 99)}


def latency(data):
    return dict(
        calls=len(data), sum_ns=sum(data), latency_ns=ranks(data), serial_qps=1e9 * len(data) / sum(data)
    )


def process(data, n):
    wall = [w["elapsed_ns"] for w in data]
    rss = [w["peak_rss_bytes"] for w in data]
    return dict(
        processes=len(data),
        process_wall_ns=ranks(wall),
        startup_ns=ranks([w["ready_after_ns"] for w in data]),
        rss_B=ranks(rss),
        max_rss_B=max(rss),
        cpu_s=sum(w["user_s"] + w["sys_s"] for w in data),
        major_faults=sum(w["major_faults"] for w in data),
        minor_faults=sum(w["minor_faults"] for w in data),
        inblock=sum(w["inblock"] for w in data),
        oublock=sum(w["oublock"] for w in data),
        lifecycle_qps=2 * n * len(data) * 1e9 / sum(wall),
    )


def contrast(lhs, rhs, first, labels, writer, earlier=None, focus=()):
    require(len(lhs) == len(rhs) == BLOCKS, "eight complete blocks required")
    totals = []
    by_lead = defaultdict(list)
    subsets = defaultdict(list)
    changes = defaultdict(int)
    signed = []
    for block, (a, b) in enumerate(zip(lhs, rhs, strict=True)):
        require(len(a) == len(b) > 0, "incomplete pair")
        x = y = 0
        hotspot = {}
        for i, ((ka, ta), (kb, tb)) in enumerate(zip(a, b, strict=True)):
            require(ka == kb and type(ta) is int and type(tb) is int and min(ta, tb) > 0, "misaligned pair")
            x += ta
            y += tb
            delta = ta - tb
            if ka in focus:
                require(ka not in hotspot, "duplicate focus case")
                hotspot[ka] = ta, tb
            changes[ka] += delta
            signed.append(delta)
            writer.writerow((*labels, block, first[block], i, ka, ta, tb, delta))
        require(set(hotspot) == set(focus), "missing focus case")
        if focus:
            sub_x = sum(u for u, v in hotspot.values())
            sub_y = sum(v for u, v in hotspot.values())
            subsets["focus"].append((sub_x, sub_y))
            subsets["others"].append((x - sub_x, y - sub_y))
            for name, (u, v) in hotspot.items():
                subsets[name].append((u, v))
        totals.append(dict(block=block, candidate_ns=x, control_ns=y, ratio=x / y))
        by_lead[first[block]].append(x / y)
    require(
        set(by_lead) == {"embedded", "http"} and all(len(x) == 4 for x in by_lead.values()), "API balance"
    )
    gm = geometric_mean
    ratios = [d["ratio"] for d in totals]
    omits = [gm(ratios[:i] + ratios[i + 1 :]) for i in range(BLOCKS)]
    slow = sorted(((k, v) for k, v in changes.items() if v > 0), key=lambda p: (-p[1], p[0]))
    exclusions = [gm(ratios[:i] + ratios[i + 2 :]) for i in range(0, BLOCKS, 2)]
    launch = {}
    if earlier is not None:
        require(len(earlier) == BLOCKS and sum(earlier) == BLOCKS // 2, "launch imbalance")
        for wanted, name in ((True, "earlier"), (False, "later")):
            launch[name] = gm(r for r, ahead in zip(ratios, earlier, strict=True) if ahead == wanted)
    return dict(
        blocks=totals,
        order_splits=launch,
        forward=gm(ratios[::2]),
        reverse=gm(ratios[1::2]),
        leave_mirror_pair_range=[min(exclusions), max(exclusions)],
        targeted={
            k: dict(
                balanced_time_ratio=gm(u / v for u, v in pairs),
                candidate_ns=sum(u for u, v in pairs),
                control_ns=sum(v for u, v in pairs),
            )
            for k, pairs in subsets.items()
        },
        pooled_time_ratio=sum(t["candidate_ns"] for t in totals) / sum(t["control_ns"] for t in totals),
        balanced_time_ratio=gm(ratios),
        reverse_pair_ratios=[gm(ratios[i : i + 2]) for i in range(0, BLOCKS, 2)],
        by_leading_api={key: gm(data) for key, data in by_lead.items()},
        leave_one_block_range=[min(omits), max(omits)],
        slower_blocks=sum(r > 1 for r in ratios),
        faster_calls=sum(d < 0 for d in signed),
        slower_calls=sum(d > 0 for d in signed),
        ties=signed.count(0),
        slower_cases=len(slow),
        worst_case_total_delta_ns=slow[:10],
    )


def flags(stats):
    """A predeclared descriptive screen, never an optimization default decision."""

    def ratio(name):
        return stats[name]["balanced_time_ratio"]

    def passed(name):
        r = stats[name]
        return (
            r["balanced_time_ratio"] < RULE["target"]
            and max(
                *r["by_leading_api"].values(),
                *r["order_splits"].values(),
                r["forward"],
                r["reverse"],
                r["leave_mirror_pair_range"][1],
            )
            < 1
        )

    low, high = RULE["sham_watch"]
    return dict(
        below_target_and_stable={k: passed(k) for k in RULE["primary"]},
        sham_outside_band=not low <= ratio("sham/scalar") <= high,
        p99_warnings=[
            k for k, v in stats.items() if v["pooled_latency_ratios"]["p99"] > RULE["tail_watch"]
        ],
        # Complementary slices use matched block denominators, so this is
        # the product-scale interaction of grouped checks and the cut test.
        group_cut_interaction=ratio("both/group") / ratio("cuts/scalar"),
    )


def report(table, names=None):
    """Calculate every accepted contrast, retaining each case and each request clock."""
    def label(suite, number):
        return str(number) if names is None else names[suite][number]

    worker_groups = defaultdict(lambda: defaultdict(list))
    timings = defaultdict(lambda: defaultdict(list))
    leads = defaultdict(dict)
    sizes = {}
    positions = defaultdict(dict)
    peaks = defaultdict(list)
    calls = iter(table["calls"])
    for j, job in enumerate(table["services"]):
        suite, mode, block = job["suite"], job["arm"], job["block"]
        sizes[suite] = job["slots"] // 8
        leads[suite][block] = job["lead"]
        positions[suite, mode][block] = job["position"]
        peaks[suite, mode].append(table["memory"][14*j + 13]["peak_B"])
        for worker in table["workers"][4*j : 4*j + 4]:
            api, phase = worker["api"], worker["condition"]
            worker_groups[suite, phase, api][mode].append(worker)
            for sweep in SWEEPS:
                blocks = timings[suite, phase, api, sweep][mode]
                require(len(blocks) == block, "missing block")
                batch = []
                for _ in range(sizes[suite]):
                    row = next(calls)
                    batch.append((label(suite, row["label"]), row["elapsed_ns"]))
                blocks.append(batch)
    require(next(calls, None) is None, "extra calls")
    observations = {}
    with io.StringIO(newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(
            (
                "suite",
                "condition",
                "api",
                "pass",
                "candidate",
                "control",
                "block",
                "first_api",
                "ordinal",
                "id",
                "candidate_ns",
                "control_ns",
                "delta_ns",
            )
        )
        for key, trials in sorted(timings.items()):
            by_mode = {mode: latency([ns for block in trials[mode] for _, ns in block]) for mode in MODES}
            differences = {}
            for a, b in PAIRS:
                suite = key[0]
                earlier = [positions[suite, a][i] < positions[suite, b][i] for i in range(BLOCKS)]
                focus = tuple(label(suite, k) for k in FOCUS[suite])
                stats = contrast(trials[a], trials[b], leads[suite], (*key, a, b), writer, earlier, focus)
                stats["pooled_latency_ratios"] = {
                    k: v / by_mode[b]["latency_ns"][k] for k, v in by_mode[a]["latency_ns"].items()
                }
                differences[a + "/" + b] = stats
            observations["/".join(key)] = dict(
                by_mode=by_mode, contrasts=differences, screen=flags(differences)
            )
        pairs = f.getvalue().encode("ascii")
    processes = {}
    for key, group in sorted(worker_groups.items()):
        require(all(len(group[mode]) == BLOCKS for mode in MODES), "incomplete workers")
        processes["/".join(key)] = {mode: process(group[mode], sizes[key[0]]) for mode in MODES}
    unit = {
        f"{suite}/{mode}": max(values) if len(values) == BLOCKS else None
        for (suite, mode), values in peaks.items()
    }
    return dict(
        observations=observations,
        processes=processes,
        unit_memory_peak_B=unit,
        pairs_sha256=hashlib.sha256(pairs).hexdigest(),
    ), pairs
