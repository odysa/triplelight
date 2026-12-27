"""B126 body experiment. Every contrast belongs to one registered case."""

from statistics import median
from typing import NamedTuple
from common import check, close, paired, uint

ARMS = ("role", "flip", "trial")
BUILD = ("encode", "write_sync", "read", "validate", "release")
KERNELS = (
    "seek_pso seek_pos prefix_pso prefix_pos range_pso range_pos frame_pso frame_pos "
    "join_ff join_fr join_rf join_rr right_ff right_rf right_fr right_rr"
).split()
GROUPS = {
    "construction_ns": BUILD[:2],
    "checked_open_ns": BUILD[2:4],
    "query_mix_ns": KERNELS,
    "target_pipeline_ns": (*BUILD, *KERNELS),
}
ORDERS = ("BCA", "ABC", "BCA", "CAB", "CBA", "BAC", "ACB")
PROOF = set("reason target donor tracked_capacity hint peak cycle_steps sparse".split())


class Contract(NamedTuple):
    stratum: str
    edges: int
    other: int
    cap: int
    control_bytes: int
    trial_change: int
    fixed: int
    hit_orientations: str
    hint: int
    peak: int


PLAN = {
    "bsbm-primary": Contract("main", 173776, 173776, 836334, 1228394, -27696, 586767, "rr", 3, 3),
    "lubm-a": Contract("main", 123500, 123500, 528780, 925607, -1783, 462924, "rr", 2, 2),
    "lubm-b": Contract("main", 123500, 123500, 542492, 925607, -1593, 462683, "rr", 2, 2),
    "bsbm-fr": Contract("companions", 173776, 8691, 836334, 664742, -27696, 23115, "fr", 3, 3),
    "bsbm-ff": Contract("companions", 173776, 86888, 836334, 959479, -27696, 317852, "ff", 3, 3),
    "identity": Contract("adverse", 8192, 8192, 33554432, 13390, 0, 11303, "all", -1, 0),
    "price": Contract("adverse", 8192, 8192, 33554432, 37064, 0, 11303, "all", -1, 0),
    "collision": Contract("adverse", 8192, 8192, 33554432, 37425, 0, 11303, "all", -1, 32),
    "admitted": Contract("adverse", 8192, 8192, 33554432, 37454, -1263, 11303, "all", 3, 8),
    "compact": Contract("donor", 1833, 1867, 16777216, 10299, -2025, 0, "rr", -1, 0),
    "expanded": Contract("donor", 1833, 1867, 16777216, 10477, -2025, 0, "rr", -1, 0),
}


def layout(case, name):
    spec = PLAN[name]
    check(
        set(case)
        == set(
            (
                "name oracle preflight runs stratum target_edges other_edges target_cap "
                "sorted_source_bytes fixed_operand_bytes fixed_capacity combined_image_bytes "
                "physical_trial_delta comparisons"
            ).split()
        ),
        "B fields",
    )
    check(case["name"] == name and case["stratum"] == spec.stratum, "case order")
    check((case["target_edges"], case["other_edges"], case["target_cap"]) == spec[1:4], "input contract")
    check(case["sorted_source_bytes"] == [16 * spec.edges, 16 * spec.other], "sorted capacities")
    check(
        case["fixed_operand_bytes"] == spec.fixed
        and uint(case["fixed_capacity"])
        and case["fixed_capacity"] >= spec.fixed
        and bool(case["fixed_capacity"]) == bool(spec.fixed),
        "fixed companion",
    )
    donor = spec.stratum == "donor"
    meta = case["preflight"]
    check(set(meta) == {"CASE", "COMPANION", "PREFLIGHT", *ARMS}, "case metadata")
    for k, n in (("CASE", 2), ("COMPANION", 3), ("PREFLIGHT", 1)):
        check(len(meta[k]) == n and all(map(uint, meta[k])), "setup timers")
    sizes = {}
    for arm in ARMS:
        observed = meta[arm]
        check(
            set(observed) == PROOF and all(uint(observed[k]) for k in PROOF - {"reason", "hint"}),
            "B writer fields",
        )
        trial = arm == "trial"
        expected = name if trial and not spec.trial_change else "ok"
        check(observed["reason"] == expected, "fallback assignment")
        check(
            observed["sparse"] == int(trial and donor) and observed["donor"] == (2720 if donor else 0),
            "donor charge",
        )
        check(
            type(observed["hint"]) is int
            and observed["hint"] == (spec.hint if trial else -1)
            and observed["peak"] == (spec.peak if trial else 0)
            and observed["cycle_steps"] == (spec.edges if trial and spec.peak else 0),
            "price walk",
        )
        check(
            0 < observed["target"] <= spec.cap
            and observed["tracked_capacity"] >= observed["target"] + observed["donor"],
            "body cap",
        )
        sizes[arm] = observed["target"] + observed["donor"] + spec.fixed
        check(sizes[arm] == spec.control_bytes + (spec.trial_change if trial else 0), "physical control")
    check(
        sizes == case["combined_image_bytes"]
        and case["physical_trial_delta"] == sizes["trial"] - sizes["role"],
        "wire accounting",
    )


def workload(truth, spec):
    check(set(truth) == set(KERNELS), "kernel roster")
    for k in KERNELS:
        n, h, r = truth[k]
        check(all(map(uint, (n, h, r))) and h <= n and h <= r and bool(h) == bool(r), "oracle counts")
        if k.startswith("frame_"):
            check(n == (6 if spec.stratum == "donor" else 9) and h == n and r == 256 * n, "frame count")
        elif k.startswith(("join_", "right_")):
            code = k[-2:] if k.startswith("join_") else k[-2:][::-1]
            check(truth["join_" + code] == truth["right_" + code[::-1]], "reversed kernel")
            present = spec.hit_orientations in (code, "all")
            expected = (93, 97) if spec.stratum == "donor" else (64, 64)
            check(n == 128 and (h, r) == (expected if present else (0, 0)), "hit and miss control")
        else:
            check(n == 256 and (not k.startswith("seek_") or h == r), "point count")


def clocks(runs):
    """Keep warm-up, enforce the actual rotation, and exclude precisely the first triplet."""
    check(len(runs) == 21, "B turns")
    table = {}
    for index, (block, seat, arm, stages, kernels) in enumerate(runs):
        b, s = divmod(index, 3)
        check(
            uint(block) and uint(seat) and (block, seat) == (b, s) and arm == ARMS[ord(ORDERS[b][s]) - 65],
            "B schedule",
        )
        check(len(stages) == 5 and all(map(uint, stages)) and len(kernels) == 16, "B stages")
        times = dict(zip(BUILD, stages, strict=True))
        for j, (label, elapsed) in enumerate(kernels):
            check(label == KERNELS[(j + 5 * b) % 16] and uint(elapsed), "B kernel order")
            times[label] = elapsed
        check(any(times.values()), "missing times")
        for key, components in GROUPS.items():
            times[key] = sum(times[k] for k in components)
        table[arm, b] = times
    return table


def verify_pair(x, y, original):
    result = paired(x, y)
    expected = dict(
        paired_trial_over_control=result["paired_median"],
        paired_delta_ns=result["median_delta"],
        control_median_ns=median(y),
        trial_median_ns=median(x),
        strict_wins=result["wins"],
        strict_losses=result["losses"],
        pairs=6,
    )
    check(set(original) == set(expected), "B paired fields")
    for k, v in expected.items():
        if k == "paired_trial_over_control" and v is not None:
            close(original[k], v, k)
        else:
            check(original[k] == v, k)
    return result


def replay(data):
    check(set(data) == {"cases", "attempts"} and data["attempts"] == ["complete"], "B receipt")
    comparisons = []
    for case, name in zip(data["cases"], PLAN, strict=True):
        spec = PLAN[name]
        layout(case, name)
        workload(case["oracle"], spec)
        recorded = case["comparisons"]
        table = clocks(case["runs"])
        check(recorded.keys() == table["trial", 1].keys(), "B metrics")
        for metric, row in recorded.items():
            check(row.keys() == {"role", "flip"}, "B control roster")
            for base in ("role", "flip"):
                x, y = ([table[a, i][metric] for i in range(1, 7)] for a in ("trial", base))
                comparison = verify_pair(x, y, row[base])
                record = dict(stratum=spec.stratum, case=name, metric=metric, arm="trial", baseline=base)
                comparisons.append((record, comparison))
    check(len(comparisons) == 550, "B contrast count")
    return comparisons


def support_groups(case):
    """Post hoc partitions by whole measured kernels. No per-request clocks can be recovered."""
    truth = case["oracle"]
    blocks = clocks(case["runs"])
    ordinary = [k for k in KERNELS if not k.startswith(("join_", "right_"))]
    joins = [k for k in KERNELS if k not in ordinary]
    active = [k for k in joins if truth[k][1] > 0]
    empty = [k for k in joins if truth[k][1] == 0]
    groups = {
        "other_queries": ordinary,
        "intersections": joins,
        "with_hits": active,
        "all_empty": empty,
        "mix_without_all_empty": ordinary + active,
    }
    for name, keys in groups.items():
        calls = sum(truth[k][0] for k in keys)
        positive = sum(truth[k][1] for k in keys)
        by_arm = {arm: [sum(blocks[arm, b][k] for k in keys) for b in range(1, 7)] for arm in ARMS}
        for base in ("role", "flip"):
            summary = paired(by_arm["trial"], by_arm[base]) if keys else None
            yield (
                dict(
                    stratum=case["stratum"],
                    case=case["name"],
                    metric=name,
                    arm="trial",
                    baseline=base,
                    kernels=len(keys),
                    calls_per_block=calls,
                    positive_per_block=positive,
                ),
                summary,
            )
