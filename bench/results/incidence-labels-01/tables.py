"""Recalculate strata on shared requests, distinguishing interior POS ordinals."""

from collections import Counter, defaultdict

from account import ARMS, UNITS, need, tsv

MISS = {"member_absent", "member_hole", "count_miss", "star_past"}


def partitions(records):
    groups = defaultdict(list)
    for i, j, op, mode, tag, cost in records:
        labels = ["*", op]
        if tag:
            labels.append(tag)
        if op.startswith(("star_", "count_", "cross_")):
            labels.append("window_ops")
        if op in ("select", "uniform_select", "pos"):
            labels.append("inverse_ops")
        for family in [mode, "*", "FH"] if mode != "I" else [mode, "*"]:
            for key in labels:
                groups[family, key].append((i, j, cost))
    return groups


def check_panel(reg, receipt, records):
    need(reg["arms"] == list(ARMS) and reg["tiny"] is False, "registered arms")
    counts = Counter(op for _, _, op, _, _, _ in records)
    need(all(counts[k] == 62 for k in MISS) and len(records) == 1154, "workload")
    # Literal answers are redacted. Check the recorded historical success condition.
    st = receipt["status"]
    need(
        st["requests"] == len(records)
        and st["matches"] == len(records) * len(ARMS)
        and st["negative"] == sum(counts[k] for k in MISS)
        and not st["failures"]
        and st["passed"] is True,
        "registered result",
    )
    groups = partitions(records)
    for op, n in (
        ("*", 763),
        ("pos", 121),
        ("pos_edge", 82),
        ("pos_interior", 39),
        ("inverse_ops", 203),
        ("window_ops", 166),
    ):
        need(len(groups["FH", op]) == n, "scope size")
    need(len(groups["I", "*"]) == 391, "unchanged control")
    return groups


def difference(rows, old, new, k):
    diffs = [(c[new][k] - c[old][k], i, j) for i, j, c in rows]
    gain = sum(delta < 0 for delta, _, _ in diffs)
    loss = sum(delta > 0 for delta, _, _ in diffs)
    return [gain, len(rows) - gain - loss, loss, *max(diffs)]


def recompute(groups):
    summary = [
        (
            "arm family op unit n seg coarse new new_vs_coarse new_vs_seg less same "
            "more max_increase worst_frame worst_request"
        ).split()
    ]
    for arm in sorted(ARMS):
        for (family, op), rows in sorted(groups.items()):
            for k, unit in enumerate(UNITS):
                seg, base, new = (
                    sum(c[name][k] for _, _, c in rows)
                    for name in ("seg", "coarse", arm)
                )
                summary.append(
                    [
                        arm,
                        family,
                        op,
                        unit,
                        len(rows),
                        seg,
                        base,
                        new,
                        f"{new / base:.6f}",
                        f"{new / seg:.6f}",
                        *difference(rows, "coarse", arm, k),
                    ]
                )
    return tsv(summary)


def contrasts(groups):
    """Supplementary paired contrasts within the F/H cohort, including negative probes."""
    summary = [
        (
            "from to op unit n before after ratio less same more max_increase "
            "worst_frame worst_request"
        ).split()
    ]
    cohort = {
        op: groups["FH", op]
        for op in ("*", "inverse_ops", "pos_edge", "pos_interior", "window_ops")
    }
    cohort["negative"] = sorted(entry for op in MISS for entry in groups["FH", op])
    for a, b in (
        ("point", "window"),
        ("window", "grid"),
        ("window", "large"),
        ("grid", "large"),
        ("seg", "window"),
        ("seg", "grid"),
        ("seg", "large"),
    ):
        for op, rows in cohort.items():
            for k, unit in enumerate(UNITS):
                before, after = (sum(c[arm][k] for _, _, c in rows) for arm in (a, b))
                summary.append(
                    [
                        a,
                        b,
                        op,
                        unit,
                        len(rows),
                        before,
                        after,
                        f"{after / before:.6f}",
                        *difference(rows, a, b, k),
                    ]
                )
    return tsv(summary)
