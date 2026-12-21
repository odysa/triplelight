"""Population matched work and timing summaries of the local YAGO contact study."""

from collections import Counter, defaultdict
from statistics import geometric_mean, median

from contact_activation_report import quantile
from contact_demo import FILES, require
from contact_yago import ARMS, ORIGINAL, schedule
from contact_yago_timing import order


def panels(data):
    refs = data["meta"]["requests"]
    frozen = {r["name"] for r in refs if r["group"] != "control"}
    extra = {r["name"] for r in refs if r["group"] == "control"}
    return {"original": frozen, "extra": extra}


def outcomes(data, panel=ORIGINAL):
    groups = defaultdict(list)
    for r in data["rows"]:
        groups[r["mode"], r["plan"], r["sweep"]].append(r)
    for mode, plan, sweep in schedule(panel):
        rows = groups[mode, plan, sweep]
        counts = Counter(r["status"] for r in rows)
        missed = sorted({r["name"] for r in rows if r["status"] == "memory_limit"})
        expired = sorted({r["name"] for r in rows if r["status"] == "timeout"})
        yield (
            mode,
            plan,
            sweep or "—",
            len(rows),
            counts["ok"],
            counts["memory_limit"],
            counts["timeout"],
            ", ".join(missed) or "—",
            ", ".join(expired) or "—",
        )


def work(data):
    # The manifest checker already required all repeated successful work
    # records for a given plan and sweep to agree, down to the demand hash.
    groups = defaultdict(list)
    for row in data["rows"]:
        if (
            row["mode"] == "ids"
            and row["call"] == 0
            and row["status"] == "ok"
            and row["factor_path"]
        ):
            groups[row["sweep"], row["plan"]].append(row)
    for panel, names in panels(data).items():
        for (sweep, plan), rows in groups.items():
            selected = [r for r in rows if r["name"] in names]
            states = [r["dispatch_path"][0] for r in selected]
            factors = [r["factor_path"][0] for r in selected]
            yield (
                panel,
                sweep,
                plan,
                len(selected),
                sum(f["sources"] * f["targets"] for f in factors),
                sum(f["scanned"] for f in factors),
                *(
                    sum(d.get(field, 0) for d in states)
                    for field in (
                        "events",
                        "edges",
                        "scheduler_ns",
                        "contact_ordinal_checks",
                        "rank_alternations",
                    )
                ),
                max(d.get("contact_promotions", 0) for d in states),
                max(d["peak_bytes"] for d in states),
            )


def detail(data):
    for r in data["rows"]:
        if (r["mode"], r["call"], r["name"]) != ("ids", 0, "typed-targets") or r["status"] != "ok":
            continue
        (f,), (d,) = r["factor_path"], r["dispatch_path"]
        yield (
            r["sweep"],
            r["plan"],
            f["count"],
            f["sources"],
            f["targets"],
            d["rows"],
            f["scanned"],
            d["events"],
            d["edges"],
            d["peak_bytes"],
        )


def protocols(arms=ARMS):
    return dict.fromkeys((mode, sweep, plan) for _, mode, sweep, _, plan in order(arms))


def trials(data, profiles, arms=ARMS):
    """Retain all attempts for rates and all-arm complete labels for percentiles."""
    by_plan = defaultdict(list)
    failed = defaultdict(set)
    for row in data["rows"]:
        key = row["mode"], row["sweep"], row["plan"]
        if row["status"] != "ok" or row["start"] != 1:
            failed[key[:2]].add(row["name"])
        if row["repeat"] >= 0:
            by_plan[key].append(row)
    for panel, names in profiles.items():
        for mode, sweep, plan in protocols(arms):
            attempts = [r for r in by_plan[mode, sweep, plan] if r["name"] in names]
            complete = [r for r in attempts if r["name"] not in failed[mode, sweep]]
            yield (panel, mode, sweep, plan), attempts, complete


def latency(trials):
    for (panel, mode, sweep, plan), attempts, complete in trials:
        values = [r[mode + "_ns"] for r in complete]
        successes = sum(r["status"] == "ok" for r in attempts)
        rate = successes * 1e9 / sum(r["wall_ns"] for r in attempts)
        yield (
            panel,
            mode,
            sweep,
            plan,
            len(attempts),
            successes,
            len(complete),
            f"{rate:.1f}",
            *(f"{quantile(values, p):.3f}" if values else "—" for p in (50, 95, 99)),
        )


def medians(rows, mode):
    clocks = defaultdict(list)
    for row in rows:
        clocks[row["name"], row["block"]].append(row[mode + "_ns"])
    require(all(len(v) == 4 for v in clocks.values()), "unbalanced timing blocks")
    return {k: median(v) for k, v in clocks.items()}


COMPARISONS = (
    *zip(ARMS, ARMS[1:]),
    ("contact-bits", "contact-switch"),
    ("retire", "contact-switch"),
)


def contrasts(trials, plans=ARMS, comparisons=COMPARISONS):
    cells = defaultdict(dict)
    for (panel, mode, sweep, plan), _, complete in trials:
        cells[panel, mode, sweep][plan] = medians(complete, mode)
    for (panel, mode, sweep), arms in cells.items():
        require(set(arms) == set(plans) and mode in FILES, "incomplete contrast")
        for left, right in comparisons:
            a, b = arms[left], arms[right]
            require(a.keys() == b.keys(), "mismatched labels")
            if not a:
                continue
            ratios = {k: a[k] / b[k] for k in a}
            worst = min(ratios, key=ratios.get)
            blocks = [
                geometric_mean(r for (_, block), r in ratios.items() if block == i) for i in (0, 1)
            ]
            yield (
                panel,
                mode,
                sweep,
                left,
                right,
                *(f"{v:.3f}" for v in blocks),
                sum(r < 1 for r in ratios.values()),
                len(ratios),
                f"{ratios[worst]:.3f}",
                f"{worst[0]}/{worst[1]}",
            )
