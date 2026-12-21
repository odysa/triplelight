#!/usr/bin/env python3
"""Paired retirement and immutable-group controls on one release and identical stores."""
from collections import Counter, defaultdict

import contact_demo as demo
from contact_demo import require
from contact_matrix import Panel

SOURCE = "bfaf463ef6dc7391bfb2133a8b10a65e05154656"
TREE = "c806215635f5c8f0941285a1ef5f238b01c19ecf"
ARMS = ("contact-groups", "contact-retire")
PANEL = Panel(SOURCE, TREE, ARMS, demo.ALL)


def check_retirement(row):
    name = row["name"]
    kind, n, m = demo.DYNAMIC[name]
    log = row["dispatch"][0]
    labels, pairs = log["contact_groups"], log["pairs"]
    cost = 516 + 28 * labels + 4 * min(n, m) + 16 * max(n, m)
    require(log["contact_index_bytes"] == (cost if pairs else 0), "wrong mutable roster charge")
    negative = log["contact_negative_pairs"]
    sources, targets = log["contact_closed_rows"], log["contact_closed_columns"]
    require(0 <= negative <= min(pairs, n + m - 1, sources + targets), "negative forest bound")
    require(sources <= max(n, m) and targets <= min(n, m), "role retired twice")
    require(0 <= log["contact_replaced_pairs"] <= log["contact_future_pairs"]
            and log["contact_future_pairs"] + log["contact_forward_pairs"] <= log["edges"],
            "credit without a distinct arrival")
    if kind == "blocks":
        visits, forward, future, replaced = ((80, 612, 317, 293) if row["sweep"] == "row"
                                              else (74, 576, 282, 240))
        require(pairs == negative == visits and log["contact_forward_pairs"] == forward
                and log["contact_future_pairs"] == future and log["contact_replaced_pairs"] == replaced,
                "overlapping row payments")
    if kind == "diagonal":
        require(sources == targets == negative == 1 and log["contact_forward_pairs"] == n - 1
                and log["contact_future_pairs"] == n - 1, "hub role payment")
    if kind in ("gap", "runs"):
        require(negative == pairs == (1 if kind == "gap" else 7), "missed negative retirement")
    if kind == "forest":
        require(pairs == negative == 2 * n - 1 and sources == targets == n, "loose negative ladder")


def compare(rows):
    paired = defaultdict(dict)
    for row in rows:
        name, _, arm, frame, sweep, mode, i = demo.identity(row)
        paired[name, frame, sweep, mode, i][arm] = row
    statuses = Counter()
    for both in paired.values():
        left, right = (both[arm] for arm in ARMS)
        statuses[(left["status"], right["status"])] += 1
        if left["status"] == right["status"] == "ok":
            a, b = left["dispatch"][0], right["dispatch"][0]
            for key in ("events", "edges", "rounds", "seeks", "frame_advances", "contact_events",
                        "contact_reserved", "contact_redeemed", "contact_reverse_pairs"):
                require(a[key] == b[key], f"retirement changed {key}")
            require(a["pairs"] >= b["pairs"], "more explicit visits")
    return {f"{a}/{b}": n for (a, b), n in sorted(statuses.items())}


def rejected(row, refs):
    """The first driver requested paired traversal, incompatible with this policy."""
    plans = [p for p in row["plans"] if p["shape"] == "rectangle"]
    require(len(plans) == 1 and plans[0]["outcome"] == "Declined" and not row["factors"],
            "unexpected retirement receipt in paired control")
    if row["status"] == "ok":
        require((row["typed"], row.get("cell")) == refs[row["name"]], "wrong fallback count")
        require(len(row["dispatch"]) == 1 and row["dispatch"][0]["strategy"] == "paired"
                and "contact_policy" not in row["dispatch"][0], "wrong fallback mode")
    else:
        require(row["status"] == "memory_limit" and not row["dispatch"], "unexpected refusal")


def verify(data, cases=demo.ALL, paired_control=False):
    rows = PANEL.sequence(data, cases)
    refs = {k: (demo.reference_bag(k), demo.reference_cell(k)) for k in cases}
    statuses = {v: Counter() for v in ARMS}
    work = {}
    for row in rows:
        arm, name = row["arm"], row["name"]
        statuses[arm][row["status"]] += 1
        if paired_control and arm == "contact-retire":
            rejected(row, refs)
            continue
        if row["status"] != "ok":
            require(row["status"] == "timeout", "unknown failure")
            continue
        demo.check_answer(row, refs, work)
        kind, n, m = demo.DYNAMIC[name]
        log = row["dispatch"][0]
        if arm == "contact-retire":
            check_retirement(row)
        if kind in ("lag", "bridge", "private") or (kind == "forest" and arm == "contact-groups"):
            require(log["pairs"] == n*m, "wrong dense exception set")
        if kind in ("bridge", "forest"):
            require(log["events"] == 10*n - 4, "unexpected ladder or bridge cost")
        if row["frame"] == "project-carry":
            require(log["project_gap"] == log["project_shared"] == 126
                    and log["project_fallback"] == 0, "projection changed")
    return dict(attempts=len(rows), statuses=statuses, matched=None if paired_control else compare(rows))


if __name__ == "__main__":
    PANEL.run(__doc__, verify, negative=True)
