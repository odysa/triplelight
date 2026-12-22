"""Replay the separate, order-controlled G22 diagnosis on every registered cell."""

from collections import Counter
from itertools import product
import json
from pathlib import Path

from . import role_guard_native as guard
from . import role_rank_native as prior
from . import role_terminal_native as native
from .role_costs import require


ROOT = Path(__file__).resolve().parents[2] / "bench/results"
ORDERED = "70eff9c4b5722479bbac7f9fcd73f822f99123d48d45142d68a50ff083fad6aa"
PRIMARY = "ff3c39f4cf5f00c6c0aa79774cec21525f199c4e33c70382c6c66b1614bba850"
ARMS = ("borrowed", "sealed")
ORDERS = ("oldest", "newest")


def stable(row):
    """Remove clocks only, including setup time."""
    out = dict(row, prepare=dict(row["prepare"]))
    for parent, key in ((out, "ns"), (out, "open_ns"), (out["prepare"], "ns")):
        value = parent.pop(key)
        require(type(value) is int and value >= 0, key)
    return out


def pair(first, second, order):
    a, b = map(stable, (first, second))
    require((a.pop("guard"), b.pop("guard")) == ARMS, "reversed pair")
    require(a["reuse"] == b["reuse"] == order, "wrong restart")
    terminal = b.pop("terminal")
    require(guard.canonical(a) == guard.canonical(b), "unequal work at fixed order")
    h = b.pop("history")
    require(
        h["peak_bytes"] <= h["peak_capacity_bytes"] <= h["transient_bytes"]
        and h["hits"] <= h["probes"] <= b["tables"]["meeting_probes"],
        "overlap price",
    )
    return b, h, terminal


def core(row):
    """Remove the charged history peaks and probe totals before checking against the primary."""
    item = dict(row)
    item.pop("reuse", None)
    for name, fields in (
        ("search", ("peak_records",)),
        ("rank_mask", ("aligned",)),
        ("tables", ("meeting_probes", "peak_bytes", "peak_capacity_bytes")),
    ):
        item[name] = {k: v for k, v in item[name].items() if k not in fields}
    return guard.canonical(item)


def cell(rows, raw, label, totals):
    base = stable(raw)
    require(base.pop("guard") == "sealed", "different primary arm")
    terminal = base.pop("terminal")
    values = {}
    for order, (result, history, actual) in rows.items():
        require(core(result) == core(base), "primary answer, rank or work changed")
        budget = result["search"]["peak_records"] - base["search"]["peak_records"]
        require(0 <= budget <= history["pushes"], "unexplained record charge")
        for k in ("ends", "present", "active", "closed", "pair_bytes", "body_bytes"):
            require(actual[k] == terminal[k], "different live traversal roster")
        probes = result["tables"]["meeting_probes"]
        values[order] = probes, history["probes"]
        totals[order + "_probes"] += probes
        totals[order + "_restart_probes"] += history["probes"]
        totals["most_extra_records"] = max(totals["most_extra_records"], budget)
        for key in (
            "peak_bytes",
            "peak_capacity_bytes",
            "peak_header_bytes",
            "transient_bytes",
        ):
            totals[key] = max(totals[key], history[key])
        totals["fixed_pairs"] += 1
    (a, p), (b, q) = map(values.get, ORDERS)
    require(a - p == b - q, "unexplained change outside restarts")
    totals["unordered_probes"] += base["tables"]["meeting_probes"]
    totals["newest_saves" if a > b else "oldest_saves" if a < b else "tie"] += 1
    totals[label + "_delta"] += a - b


def audit():
    names = {
        f"{path}/{order}-{family}"
        for path, order, family in product(
            ("star", "plus"), ("joint", "role"), ("citations", "skew")
        )
    }
    grid = native.forecasts(native.lookup.builds.PINS)
    signed = guard.role_panels.load(
        ROOT / "role-recovery-v15", PRIMARY, {"sealed/" + key for key in grid}
    )
    planned = {f"{d}-{arm}/{name}" for d, arm, name in product(ORDERS, ARMS, names)}
    follow = guard.role_panels.load(ROOT / "role-sealed-order", ORDERED, planned)
    totals = Counter()
    for name in sorted(names):
        item = grid[name]
        spec = guard.plan(
            "sealed/" + name, item["packet"], item["image"], native.SOURCE
        )
        parent = signed / ("sealed/" + name)
        require(
            guard.canonical(guard.read(parent / "plan.json")) == guard.canonical(spec),
            "parent",
        )
        batch = {}
        for order, arm in product(ORDERS, ARMS):
            panel = follow / f"{order}-{arm}/{name}"
            plan = dict(
                spec,
                jobs=spec["jobs"][18:],
                flags=dict(spec["flags"], guard=arm, reuse=order),
            )
            require(
                guard.canonical(plan)
                == guard.canonical(guard.read(panel / "plan.json")),
                "wrong plan",
            )
            for i, job in enumerate(plan["jobs"]):
                require(job[0] == "Meeting", "different schedule")
                batch[i, order, arm] = prior.capture(panel / str(i), item, plan, job)[0]
        for i, job in enumerate(spec["jobs"][18:]):
            control = prior.capture(parent / str(i + 18), item, spec, job)[0]
            rows = {
                d: pair(batch[i, d, "borrowed"], batch[i, d, "sealed"], d)
                for d in ORDERS
            }
            cell(rows, control, name.split("-")[-1], totals)
    require(totals["fixed_pairs"] == 96, "incomplete follow-up")
    return totals


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
