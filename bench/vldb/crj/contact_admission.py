"""Audit deferred rank construction on order-sensitive compressed stores."""

from collections import Counter, defaultdict

import contact_demo as demo
from contact_activation import WORK
from contact_admission_shapes import EXTRA
from contact_demo import require
from contact_matrix import Panel
from contact_rent_yago import decision

SOURCE = "d139e50295e7171e05a5462268c35a119cd2ab31"
TREE = "6be5c64638013bbde31b46ec520c2762f3093520"
ARMS = ("contact-retire", "contact-switch", "contact-rent", *demo.HISTORY)
REPLAY = ("one-cell", "billion-cell", "credit", "anchor", "blocks", "trap", "split33")
CASES = {**EXTRA, **{name: demo.REGISTERED[name] for name in REPLAY}}
PANEL = Panel(SOURCE, TREE, ARMS, CASES)
SMOKE = tuple(name for name in EXTRA if name.endswith("-192"))


def ledger(d, m, n):
    policy = d["contact_policy"]
    if policy == "rent":
        return decision(d, m, n)
    if policy not in ("replay", "restore", "recover"):
        require("rent_state" not in d and "history_bytes" not in d, "unexpected history")
        return policy
    count, promoted, retired, owned = (
        d["history_" + key] for key in ("nominations", "promotions", "retired", "assignments")
    )
    require(
        not d["history_limited"]
        and d["history_bytes"] == (20 * n if d["pairs"] else 0)
        and max(retired, promoted) <= count <= d["contact_live_columns"]
        and owned <= d["contact_live_columns"]
        and count <= d["rent_calls"],
        "invalid history costs",
    )
    ordinary = dict(d, contact_policy="rent")
    if d["rent_state"] == "upgrade":
        live, residual = divmod(d["rent_remaining"], m - d["rent_rows"])
        require(not residual and owned <= live, "bad restored width")
        width = 1 << (live - 1).bit_length()
        extra = (d["contact_live_columns"] - live) * 8
        if policy in ("restore", "recover"):
            extra += 8 * ((width + 63) // 64)
        ordinary["rent_request"] -= extra
        require(
            d["contact_promotions"] >= promoted and d["rank_assignments"] >= owned,
            "unaccounted restored decisions",
        )
    else:
        require(retired == owned == promoted == 0, "partial ownership retained without upgrade")
    return decision(ordinary, m, n)


def interference(name, d):
    kind, n, _ = CASES[name]
    if name not in EXTRA or d["inverse"]:
        return
    policy = d["contact_policy"]
    a = n // 3
    calls = {}
    if kind == "decoy":
        events = 38 * n // 3 - 6
        calls = {"switch": 3 * n + a - 3, "rent": 9 * n + 2 + (n - 10) * (a + 1)}
    elif kind == "cached":
        events = 8 * n + 4 * a - 6
        calls = {
            "full": 2 * n + a - 1,
            "paid": a * n + 2 * n - 2,
            "replay": 6 * n - 1 + (n - 6) * (a + 2),
            "restore": 6 * n - 1 + 2 * (n - 6),
        }
    elif kind == "threshold":
        events = 82 * (n // 6) - 6
        calls = {"full": 2 * n - 1, "restore": 62 * (n // 6) + n - 15}
    else:
        events = 12 * n
        if policy in ("restore", "recover"):
            require(d["history_retired"] == 1, "removed nomination lost")
    require(d["events"] == events, "interference family has different paid events")
    if kind == "decoy":
        calls["full"] = calls["switch"]
        calls["restore"] = 9 * n + a - 1 + 2 * (n - 9)
        calls["replay"] = calls["restore"]
    if "restore" in calls:
        calls["recover"] = calls["restore"]
    if policy in calls:
        require(d["pairs"] == calls[policy], "unexpected obstruction count")


def verify(data, cases=CASES):
    rows = PANEL.sequence(data, cases)
    refs = {k: (demo.reference_bag(k), demo.reference_cell(k)) for k in cases}
    statuses = {arm: Counter() for arm in ARMS}
    matched = defaultdict(dict)
    logs, seen = {}, {}
    for row in rows:
        name, _, arm, frame, sweep, mode, i = demo.identity(row)
        status = row["status"]
        statuses[arm][status] += 1
        matched[name, frame, sweep, mode, i][arm] = status
        if status != "ok":
            require(status in ("memory_limit", "timeout"), "unexpected synthetic failure")
            continue
        demo.check_answer(row, refs, seen)
        d = row["dispatch"][0]
        key = name, frame, sweep, d["contact_policy"]
        stable = {k: v for k, v in d.items() if not k.endswith("_ns")}
        require(logs.setdefault(key, stable) == stable, "physical or replay drift")
    purchases, actions = {}, {}
    for (name, frame, sweep, policy), d in logs.items():
        m, n = sorted(CASES[name][1:], reverse=True)
        target = ledger(d, m, n)
        interference(name, d)
        paid = tuple(d[k] for k in WORK if k not in ("seeks", "frame_advances"))
        require(purchases.setdefault((name, sweep), paid) == paid, "changed traversal")
        io = d["seeks"], d["frame_advances"]
        require(actions.setdefault((name, frame, sweep), io) == io, "changed physical work")
        if frame == "project-carry":
            require(
                d["project_fallback"] == 0 and d["project_gap"] == d["project_shared"] == 126,
                "mixed storage path changed",
            )
        linked = logs.get((name, frame, sweep, "retire"))
        if linked:
            require(d["pairs"] <= linked["pairs"], "extra decisions")
            if target == "retire":
                require(d["demand_sha256"] == linked["demand_sha256"], "wrong linked stream")
        if policy == "recover":
            control = logs.get((name, frame, sweep, "restore"))
            require(not d["window_declined"], "integrated window declined")
            if control:
                require(
                    control["demand_sha256"] == d["demand_sha256"],
                    "integrated replay changed order",
                )
                for key in (
                    "history_promotions",
                    "history_assignments",
                    "rent_calls",
                    "pairs",
                    "rent_state",
                ):
                    require(control[key] == d[key], "integrated replay changed decisions")
        if policy in ("replay", "restore", "recover") and d["rent_state"] == "upgrade":
            control = "paid" if policy == "replay" else "full"
            eager = logs.get((name, frame, sweep, control))
            if eager:
                require(
                    eager["contact_promotions"] == d["contact_promotions"],
                    "different promotion count",
                )
    pairs = Counter("/".join(r[a] for a in ARMS) for r in matched.values())
    return dict(attempts=len(rows), statuses=statuses, matched=pairs)


if __name__ == "__main__":
    PANEL.run(__doc__, verify)
