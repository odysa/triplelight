#!/usr/bin/env python3
"""Evaluate ordered retirement, sparse first-label successors and one promoted meeting."""
from collections import Counter, defaultdict
from itertools import combinations

import contact_demo as demo
from contact_demo import require
from contact_matrix import Panel
from contact_retire import check_retirement

SOURCE = "3ebbd05ed0fd5d7949d6c09d6bd1e1ab163ddc91"
TREE = "6615756bce3d60a70118aa192000d9d9e3996a01"
ARMS = ("contact-retire", *demo.SUCCESSORS)
PANEL = Panel(SOURCE, TREE, ARMS, demo.DYNAMIC)
WORK = ("events", "edges", "rounds", "seeks", "frame_advances", "contact_events",
        "contact_reserved", "contact_redeemed", "contact_reverse_pairs")
DETAIL = ("contact_ordinal_checks", "contact_local_hops", "contact_direct_skips",
          "contact_group_skips", "contact_promotions", "contact_preclosed",
          "contact_negative_pairs", "contact_paid", "contact_jump_bytes", "contact_index_bytes")


def check_successor(row):
    kind, n, m = demo.DYNAMIC[row["name"]]
    log = row["dispatch"][0]
    pairs = log["pairs"]
    checks, hops, direct, groups, promotions, preclosed, negative, paid, jumps, charge = (
        log[k] for k in DETAIL)
    pivot = row["arm"] == "contact-pivot"
    labels, live = log["contact_groups"], log["contact_live_columns"]
    base = 512 + 16 * max(n, m) + 8 * labels + (48 if pivot else 36) * live
    require(charge == (base if pairs else 0), "incorrect roster charge")
    require(0 <= promotions <= int(pivot) and 0 <= preclosed <= live, "bad activation summary")
    require(0 <= negative <= min(n + m - 1, paid) and 0 <= paid <= pairs <= checks,
            "unsupported charge for explicit decision")
    require(paid <= log["events"] - log["contact_events"], "paid without purchase")
    require(pairs + direct + groups == checks, "unaccounted ordinal inspection")
    require(not log["contact_jump_limited"], "pressure changed successor costs")
    # One lookup per check and at most one extra terminal lookup per row.
    # There are at most as many local marks per layer as reverse edges.
    bound = ((1 + promotions) * log["edges"] + checks + max(n, m)) * (1 + min(n, m).bit_length())
    require(0 <= hops <= bound, "path compression bound violated")
    max_slots = max(4, 1 << max(0, log["edges"] - 1).bit_length())
    require(0 <= jumps <= (1 + promotions) * 4 * max_slots and jumps % 4 == 0
            and bool(jumps) == bool(hops), "arrival index memory mismatch")
    require(charge + jumps <= log["peak_bytes"], "missing reservation")
    if kind == "private":
        require(pairs == (4*n - 7 if pivot else n*n) and promotions == int(pivot),
                "private witness activation mismatch")
    if kind == "bridge":
        require(pairs == (2*n - 1 if pivot else 3*n - 2), "shared witness activation mismatch")
    if kind in ("lag", "barrier"):
        require(pairs == 2*n - 1 and promotions == 0, "bounded first-label case changed")
    if kind == "barrier" and row["sweep"] == "row":
        require((checks, hops) == (2*n - 1, 2*n - 3), "first-label barrier not compressed")


def compare(rows):
    paired = defaultdict(dict)
    for row in rows:
        name, _, arm, frame, sweep, mode, i = demo.identity(row)
        paired[name, frame, sweep, mode, i][arm] = row
    outcomes = Counter()
    for entries in paired.values():
        outcomes["/".join(entries[key]["status"] for key in ARMS)] += 1
        for before, after in combinations(ARMS, 2):
            a, b = entries[before], entries[after]
            if a["status"] != "ok" or b["status"] != "ok":
                continue
            left, right = a["dispatch"][0], b["dispatch"][0]
            for key in WORK:
                require(left[key] == right[key], f"unequal traversal work for {key}")
            require(left["pairs"] >= right["pairs"], "unexpected new explicit visit")
            if before == "contact-frontier":
                require(left["contact_paid"] == right["contact_paid"], "changed paid decisions")
    return dict(outcomes)


def verify(data, cases=demo.DYNAMIC):
    rows = PANEL.sequence(data, cases)
    refs = {k: (demo.reference_bag(k), demo.reference_cell(k)) for k in cases}
    statuses = {arm: Counter() for arm in ARMS}
    work, observed = {}, {}
    for row in rows:
        name, arm = row["name"], row["arm"]
        statuses[arm][row["status"]] += 1
        if row["status"] != "ok":
            require(row["status"] == "timeout", "unknown failure")
            continue
        demo.check_answer(row, refs, work)
        kind, n, _ = demo.DYNAMIC[name]
        log = row["dispatch"][0]
        if arm == "contact-retire":
            check_retirement(row)
            if kind in ("bridge", "lag", "private", "barrier", "split"):
                require(log["pairs"] == n*n, "lost static exception")
        else:
            check_successor(row)
            key = (name, arm, row["sweep"])
            current = tuple(log[k] for k in DETAIL)
            require(observed.setdefault(key, current) == current, "unstable activation costs")
        if kind in ("bridge", "private", "forest"):
            require(log["events"] == 10*n - 4, "unexpected traversal cost")
        if kind == "barrier":
            require(log["events"] == 8*n - 2, "unexpected barrier cost")
        if row["frame"] == "project-carry":
            require(log["project_gap"] == log["project_shared"] == 126
                    and log["project_fallback"] == 0, "projection changed")
    return dict(attempts=len(rows), statuses=statuses, matched=compare(rows))


if __name__ == "__main__":
    PANEL.run(__doc__, verify)
