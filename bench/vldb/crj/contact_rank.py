#!/usr/bin/env python3
"""Compare small witness subsets and ordered ranks on overlapping private paths."""
from collections import Counter, defaultdict

import contact_demo as demo
from contact_activation import WORK
from contact_demo import require
from contact_matrix import Panel
from contact_rank_shapes import CASES, PROFILE

SOURCE = "2191524584c6622c162de1ccf47075c71956e3a9"
TREE = "63d10132b36f0e1afe11d9a80388fbb4c1d5db26"
ARMS = ("contact-pivot", *demo.RANKED)
PANEL = Panel(SOURCE, TREE, ARMS, CASES)


def capacity(size, smallest=4):
    return max(smallest, 1 << (size-1).bit_length()) if size else 0


def index_bytes(n, plan):
    if plan == "pivot":
        return 512 + 72*n
    if plan == "double":
        return 1024 + 96*n
    runs = int(plan == "runs")
    return 1024 + (68 + 16*runs)*n + (8 + 8*runs)*capacity(n)


def directory_bytes(n, d):
    labels, postings, layers = (d["rank_" + k] for k in ("labels", "postings", "layers"))
    records = capacity(labels)
    slots = capacity((4*labels + 2)//3, 8)
    return 24*records + 4*slots + 8*capacity(postings) + 48*capacity(layers) + 12*n*layers


def check_index(row):
    shape, n, k, q = PROFILE[row["name"]]
    d = row["dispatch"][0]
    plan = d["contact_policy"]
    require(plan == row["arm"].removeprefix("contact-"), "wrong rank control")
    require(d["contact_groups"] == d["contact_live_columns"] == n, "wrong private contacts")
    require(d["contact_index_bytes"] == index_bytes(n, plan), "wrong static index charge")
    require(not d["contact_index_declined"] and not d["contact_jump_limited"], "partial index")
    calls, paid = d["pairs"], d["contact_paid"]
    skipped = d["contact_group_skips"] + d["contact_direct_skips"]
    require(0 <= paid <= calls <= n*n and paid <= d["events"] - d["contact_events"], "bad payment")
    require(d["contact_negative_pairs"] == 0 and d["contact_bulk"] + calls == n*n,
            "expected positive product")
    promotions = d["contact_promotions"]
    charge = d["contact_index_bytes"] + d["contact_jump_bytes"]
    if plan in ("pivot", "double"):
        require(promotions <= (1 if plan == "pivot" else 2) and "rank_layers" not in d,
                "incorrect layer ablation")
    else:
        require(not d["rank_limited"] and not d["rank_released"], "rank table denied")
        require(promotions <= d["rank_assignments"] <= n, "nonunique owner")
        require(d["rank_layers"] * ((n+1)//2) <= d["edges"], "unfunded complement")
        require(d["rank_bytes"] == directory_bytes(n, d), "directory growth charge")
        require(calls == paid + d["rank_cached_new"] + d["rank_order"] + d["rank_conflicts"],
                "unclassified explicit call")
        require(0 <= d["rank_alternations"] <= d["rank_jumps"] and d["rank_full"] <= n
                and d["rank_locks"] <= n, "impossible skip counts")
        if plan in ("prefix", "universal"):
            require(d["rank_layers"] == d["rank_locks"] == d["rank_dense_jumps"] == 0, "dense leak")
        if plan == "prefix":
            require(d["rank_full"] == 0, "universal certificate leaked")
        if plan in ("runs", "bits"):
            require(d["rank_order"] == 0, "missed a reached owner")
        skipped += d["rank_jumps"] + d["rank_dense_jumps"]
        charge += d["rank_bytes"]
    require(d["contact_ordinal_checks"] == skipped + calls, "wrong roster work")
    require(charge <= d["peak_bytes"], "unaccounted memory")
    if shape == "trap" and row["sweep"] == "row" and plan in ("prefix", "universal", "dense"):
        require(calls == n*n, "prefix obstruction is missing")
    if shape == "dilute":
        require(q > 0 and k == 3, "bad dilution")


def verify(data, cases=CASES):
    rows = PANEL.sequence(data, cases)
    refs = {k: (demo.reference_bag(k), demo.reference_cell(k)) for k in cases}
    statuses = {arm: Counter() for arm in ARMS}
    work, costs, details = {}, {}, {}
    matched = defaultdict(dict)
    for row in rows:
        name, _, arm, frame, sweep, mode, i = demo.identity(row)
        status = row["status"]
        statuses[arm][status] += 1
        matched[name, frame, sweep, mode, i][arm] = status
        if status != "ok":
            require(status in ("timeout", "memory_limit"), "unreported outcome")
            continue
        demo.check_answer(row, refs, work)
        check_index(row)
        d = row["dispatch"][0]
        physical = tuple(d[k] for k in WORK) + (d["contact_paid"],)
        require(costs.setdefault((name, sweep), physical) == physical, "changed purchases")
        logical = {k: v for k, v in d.items() if k.startswith(("contact_", "rank_")) and k != "contact_ns"}
        require(details.setdefault((name, sweep, arm), logical) == logical, "unstable index work")
    patterns = Counter("/".join(v[arm] for arm in ARMS) for v in matched.values())
    return dict(attempts=len(rows), statuses=statuses, matched=dict(patterns))


if __name__ == "__main__":
    PANEL.run(__doc__, verify)
