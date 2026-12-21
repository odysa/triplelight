"""Compare delayed and immediate CRJ suffix indexes on deterministic compressed stores."""

from collections import Counter, defaultdict

import contact_demo as demo
from contact_activation import WORK
from contact_demo import require
from contact_matrix import Panel
from contact_rent_shapes import EXTRA, SCALES
from contact_rent_yago import ARMS, SOURCE, TREE, decision, work

REPLAY = (
    "tall",
    "trap",
    "blocks",
    "one-cell",
    "one-row",
    "billion",
    "billion-cell",
    "billion-runs",
    "billion-row",
    "billion-outlier",
    "billion-detour",
    *(p + k for k in ("forest", "private", "alternation") for p, _ in SCALES),
)
CASES = {**EXTRA, **{name: demo.REGISTERED[name] for name in REPLAY}}
PANEL = Panel(SOURCE, TREE, ARMS, CASES)


def accounting(name, d):
    kind, a, b = CASES[name]
    m, n = max(a, b), min(a, b)
    policy = d["contact_policy"]
    if policy in ("forecast", "rent"):
        target = decision(d, m, n)
    else:
        require("rent_state" not in d, "unexpected adaptive decision")
        target = policy
    linked = target != "switch"
    groups, active = d["contact_groups"], d["contact_live_columns"]
    cost = (
        516 + 28 * groups + 4 * n + 16 * m
        if linked
        else 1280 + 16 * m + 8 * groups + 44 * active + 8 * (1 << (active - 1).bit_length())
    )
    require(d["contact_index_bytes"] == (cost if d["pairs"] else 0), "wrong initial charge")
    require(
        d["contact_negative_pairs"]
        <= min(m + n - 1, d["contact_closed_rows"] + d["contact_closed_columns"]),
        "exhaustion forest violated",
    )
    require(
        d["contact_replaced_pairs"] <= d["contact_future_pairs"]
        and d["contact_future_pairs"] + d["contact_forward_pairs"] <= d["edges"],
        "unfunded credits",
    )
    if name in EXTRA:
        if policy == "forecast":
            expected = m * n - int(kind in ("anchor", "credit"))
            require(d["rent_upper"] == expected, "wrong first-contact exception count")
        if kind == "anchor":
            require(
                d["contact_reserved"] == d["contact_redeemed"] == 1,
                "missing delayed reverse reservation",
            )
        if kind == "credit" and not d["inverse"]:
            require(
                d["contact_future_pairs"] == d["contact_replaced_pairs"] == 1,
                "missing authoritative row replacement",
            )
    return target


def verify(data, cases=CASES):
    rows = PANEL.sequence(data, cases)
    refs = {k: (demo.reference_bag(k), demo.reference_cell(k)) for k in cases}
    statuses = {arm: Counter() for arm in ARMS}
    paired = defaultdict(dict)
    logs, seen = {}, {}
    for row in rows:
        name, _, arm, frame, sweep, mode, i = demo.identity(row)
        status = row["status"]
        statuses[arm][status] += 1
        paired[name, frame, sweep, mode, i][arm] = status
        if status != "ok":
            require(status in ("memory_limit", "timeout"), "unknown synthetic outcome")
            continue
        demo.check_answer(row, refs, seen)
        d = row["dispatch"][0]
        stable = {k: v for k, v in d.items() if not k.endswith("_ns")}
        key = name, frame, sweep, d["contact_policy"]
        require(logs.setdefault(key, stable) == stable, "surface or replay changed work")
    purchases, actions = {}, {}
    for (name, frame, sweep, policy), d in logs.items():
        target = accounting(name, d)
        # A carry step replaces one seek at the same logical event.
        paid = tuple(d[k] for k in WORK if k not in ("seeks", "frame_advances"))
        require(purchases.setdefault((name, sweep), paid) == paid, "changed traversal events")
        io = d["seeks"], d["frame_advances"]
        require(actions.setdefault((name, sweep, frame), io) == io, "changed reader actions")
        if frame == "project-carry":
            require(
                d["project_fallback"] == 0 and d["project_gap"] == d["project_shared"] == 126,
                "changed shared projection",
            )
        control = logs.get((name, frame, sweep, target or "retire"))
        if control is None:
            continue
        if target is None:
            require(d["pairs"] <= control["pairs"], "extra suffix demands")
        elif policy != target:
            require(work(d) == work(control), "different work from chosen control")
    matches = Counter("/".join(v[arm] for arm in ARMS) for v in paired.values())
    return dict(attempts=len(rows), statuses=statuses, matched=matches)


if __name__ == "__main__":
    PANEL.run(__doc__, verify)
