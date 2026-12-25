"""Descriptive paired contrasts with exact same-slot deletions."""

import math

from .answers import KINDS, ORDERS, WORK, SEQUENCE


def label(i):
    order, sample, kind = SEQUENCE[i]
    return f"{ORDERS[order]}/{sample}/{kind}"


def traffic(rows):
    def total(group):
        return {
            k: (max if k.startswith("peak_") else sum)(r[k] for r in group)
            for k in WORK
        }

    return dict(
        all=total(rows),
        by_order={
            name: total([r for r in rows if r["order"] == i])
            for i, name in enumerate(ORDERS)
        },
        by_kind={k: total([r for r in rows if r["kind"] == k]) for k in KINDS},
    )


def compare(paired, indices):
    clocks = [paired[i] for i in indices]
    a, e = zip(*clocks)
    logs = [math.log(x / y) for x, y in clocks]
    return dict(
        n=len(indices),
        A_ns=sum(a),
        E_ns=sum(e),
        A_minus_E_ns=sum(a) - sum(e),
        E_faster=sum(x > y for x, y in clocks),
        ties=sum(x == y for x, y in clocks),
        E_slower=sum(x < y for x, y in clocks),
        A_over_E_sum=round(sum(a) / sum(e), 8),
        A_over_E_geomean=round(math.exp(math.fsum(logs) / len(indices)), 8),
    )


def sensitivity(paired):
    slots = set(range(len(paired)))

    def measure(ids):
        return compare(paired, sorted(ids))

    subsets = {}
    for field, names in enumerate((ORDERS, range(4), KINDS)):
        families = {}
        for pos, name in enumerate(names):
            subset = {
                i
                for i, key in enumerate(SEQUENCE)
                if key[field] == (name if field == 2 else pos)
            }
            families[str(name)] = dict(
                only=measure(subset), without=measure(slots - subset)
            )
        subsets[("order", "anchor", "kind")[field]] = families
    stored = {
        i
        for i, (order, _, _) in enumerate(SEQUENCE)
        if ORDERS[order] not in ("SOP", "OPS")
    }
    subsets["stored"] = measure(stored)
    subsets["synthesized"] = measure(slots - stored)
    paired_outliers = []
    sign_flips = {}
    combined = measure(slots)
    for i in sorted(slots, key=lambda i: -max(paired[i])):
        after = measure(slots - {i})
        if after["A_minus_E_ns"] * combined["A_minus_E_ns"] < 0:
            a, e = paired[i]
            sign_flips[label(i)] = dict(
                other_delta=after["A_minus_E_ns"],
                slot_delta=a - e,
                break_even_weight=round(-after["A_minus_E_ns"] / (a - e), 9),
            )
        if len(paired_outliers) < 8:
            a, e = paired[i]
            paired_outliers.append(dict(slot=label(i), A_ns=a, E_ns=e, without=after))
    return dict(
        all=combined,
        **subsets,
        largest_by_max=paired_outliers,
        singleton_deletions_reversing_total=sign_flips,
    )


def analyze(batches, starts):
    signs = []
    cold = {}
    for rnd in (0, 3):
        a, e = (f"{rnd}-{arm}-cold" for arm in "AE")
        paired = [
            (x["ns"], y["ns"]) for x, y in zip(batches[a], batches[e], strict=True)
        ]
        signs.append([(x > y) - (x < y) for x, y in paired])
        summary = sensitivity(paired)
        for field in ("wall_ns", "sum_ns", "process_rss_bytes"):
            summary[field + "_A_over_E"] = round(starts[a][field] / starts[e][field], 8)
        summary["both_with_preparation_A_over_E"] = round(
            (starts[a]["wall_ns"] + starts[a]["preparation_ns"])
            / (starts[e]["wall_ns"] + starts[e]["preparation_ns"]),
            8,
        )
        cold[str(rnd)] = summary
    return dict(
        cold=cold,
        both_E_faster=sum(x == y == 1 for x, y in zip(*signs)),
        both_E_slower=sum(x == y == -1 for x, y in zip(*signs)),
        sign_changed=sum(x != y for x, y in zip(*signs)),
        E_traffic_each_start=traffic(batches["0-E-cold"]),
    )
