#!/usr/bin/env python3
"""Replay online local-mask cancellations on a frozen pair of query workers."""
from collections import Counter, defaultdict

import contact_demo as demo
from contact_activation import WORK
from contact_demo import require
from contact_mask_shapes import EXTRA, PROFILE, REPLAY
from contact_matrix import Panel
from contact_rank import capacity, directory_bytes

SOURCE = "67eead45adb5a4482c6566ae59696064952eee7d"
TREE = "006bb346665ed4b31eb7d252fad9da91e374a045"
ARMS = ("contact-bits", *demo.MASKED)
CASES = {**EXTRA, **{name: demo.REGISTERED[name] for name in REPLAY}}
PANEL = Panel(SOURCE, TREE, ARMS, CASES)


def check_memo(d, checks):
    policy = d["contact_policy"]
    if policy == "bits" or (policy == "switch" and "mask_queries" not in d):
        require(not any(k.startswith("mask_") for k in d), "unexpected memo")
        return 0
    require(d["mask_queries"] > 0 and not d["mask_limited"], "unfunded memo")
    if policy == "switch":
        require(d["rank_alternations"] > 0, "early switch")
    else:
        require(d["contact_local_hops"] == d["contact_jump_bytes"] == 0, "duplicate local index")
        require(d["mask_probes"] == checks + d["mask_local"], "unclassified leaf")
    require(0 <= d["mask_probes"]-d["mask_local"] <= checks, "leaf excess")
    require(d["mask_queries"] <= d["mask_nodes"] >= d["mask_probes"], "impossible traversal")
    require(0 <= d["mask_cleared"] <= d["mask_bits"] and
            d["mask_live"] <= d["mask_bits"]-d["mask_cleared"] <= 32*d["mask_live"],
            "lost suppression bits")
    require(d["mask_fills"] <= d["mask_bits"] <= 32*d["mask_fills"], "bad mask width")
    records = d["mask_records"]
    high = d["mask_high"]
    require(d["mask_live"] <= records <= max(16, 2*high+1) and d["mask_live"] <= high,
            "unbounded tombstones")
    if policy in ("branch", "cache"):
        require(records == d["mask_live"] and d["mask_cleared"] == d["mask_compactions"] == 0,
                "unexpected coalescing")
    if policy != "cache":
        require(high <= 2*d["edges"], "too many suppression keys")
    charge = 16*capacity(records) + 4*capacity((4*records+2)//3, 8)
    require(d["mask_bytes"] == charge, "incorrect memo charge")
    return charge


def check_index(row):
    kind, n, _ = CASES[row["name"]]
    d = row["dispatch"][0]
    plan = d["contact_policy"]
    require(plan == row["arm"].removeprefix("contact-"), "wrong suppression control")
    require(not d["rank_limited"] and not d["rank_released"] and not d["contact_jump_limited"],
            "partial activation")
    groups = d["contact_groups"]
    require(d["contact_live_columns"] == n and 1 <= groups <= n, "wrong live domain")
    static = 1024 + 60*n + 8*groups + 8*capacity(n) + 256*(plan != "bits")
    require(d["contact_index_bytes"] == static, "wrong rank index charge")
    require(d["rank_bytes"] == directory_bytes(n,d), "wrong owner directory charge")
    require(d["contact_promotions"] <= d["rank_assignments"] <= n and
            d["rank_layers"] * ((n+1)//2) <= d["edges"], "unfunded owner or complement")
    calls = d["pairs"]
    checks = d["contact_ordinal_checks"]
    require(d["contact_negative_pairs"] == 0 and d["contact_bulk"] + calls == n*n, "wrong sign")
    require(calls == d["contact_paid"] + d["rank_cached_new"] + d["rank_conflicts"] and
            d["rank_order"] == 0, "lost reached owner")
    require(calls+d["contact_direct_skips"]+d["contact_group_skips"]+
            d["rank_jumps"]+d["rank_dense_jumps"] == checks, "wrong ordinal work")
    memo = check_memo(d, checks)
    require(static+d["rank_bytes"]+d["contact_jump_bytes"]+memo <= d["peak_bytes"],
            "uncharged reservation")
    if row["sweep"] != "row":
        return
    if kind == "mask" and PROFILE[row["name"]][1] == 2:
        require((d["events"], calls) == (10*n-4, 5*n//2-1), "alternating exposure changed")
        if plan == "bits":
            require((checks, d["rank_alternations"]) == ((n*n+3*n-2)//2, (n-3)*(n//2-2)),
                    "missing obstruction")
        elif plan != "switch":
            require(d["mask_queries"] == 4*n-5, "nonlinear lookup count")
    if kind == "overflow":
        require(d["contact_promotions"] > 31, "missing high-rank check")


def verify(data, cases=CASES):
    rows = PANEL.sequence(data, cases)
    refs = {k: (demo.reference_bag(k), demo.reference_cell(k)) for k in cases}
    statuses = {arm: Counter() for arm in ARMS}
    work, decisions, observed = {}, {}, {}
    matched = defaultdict(dict)
    for row in rows:
        name, _, arm, frame, sweep, mode, i = demo.identity(row)
        status = row["status"]
        statuses[arm][status] += 1
        matched[name,frame,sweep,mode,i][arm] = status
        if status != "ok":
            require(status in ("timeout", "memory_limit"), "unverified failure")
            continue
        demo.check_answer(row, refs, work)
        check_index(row)
        d = row["dispatch"][0]
        purchases = tuple(d[k] for k in (*WORK, "pairs", "contact_paid", "demand_sha256"))
        require(decisions.setdefault((name,sweep), purchases) == purchases, "changed query work")
        metrics = {k: v for k, v in d.items() if k.startswith(("contact_", "rank_", "mask_"))
                   and k != "contact_ns"}
        require(observed.setdefault((name,sweep,arm),metrics) == metrics, "unstable mask work")
    patterns = Counter("/".join(v[arm] for arm in ARMS) for v in matched.values())
    return dict(attempts=len(rows),statuses=statuses,matched=dict(patterns))


if __name__ == "__main__":
    PANEL.run(__doc__, verify)
