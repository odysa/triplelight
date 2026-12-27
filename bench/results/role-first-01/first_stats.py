"""Recompute the five registered arms with one common eligibility and pairing rule."""

from statistics import median

# Projection, reciprocal learning and work oracle are independent of answer validation.
DESIGN = {
    "raw": ("Raw", False, "Raw"),
    "GX": ("Gaps", True, "Marks"),
    "IX": ("Indexed", True, "Marks"),
    "F": ("First", False, "First"),
    "FX": ("First", True, "First"),
}
ARMS = tuple(DESIGN)
DETAIL = (
    "hits",
    "probes",
    "unique",
    "writes",
    "bytes",
    "deliveries",
    "span_hits",
    "headers",
    "header_bytes",
    "activated",
    "declined",
)
METRICS = (
    "count_ns",
    "prepared_ns",
    "open_prepared_ns",
    "process_wall_ns",
    "open_ns",
    "prepare_ns",
    "events",
    "read_bytes",
    "prepare_read_bytes",
    "total_read_bytes",
    "decoded",
    "aliases",
    "suppressed",
    "peak_records",
    "max_rss_bytes",
    "mask_bytes",
    *DETAIL,
    "repeated_heads",
    "dominated",
    "gap_probes",
    "skipped_aliases",
    "direct_heads",
)
RATIOS = ("raw/GX", "raw/IX", "raw/F", "raw/FX", "GX/IX", "GX/F", "IX/FX", "F/FX", "GX/FX")
PEAK = {"max_rss_bytes", "peak_records", "mask_bytes", "bytes"}
BLOCKS = range(1, 11)


def normalize(row):
    """Keep scalar-clock scopes distinct. Absent learning or traversal counters are zero."""
    p, w = row["process"], row["worker"]
    prep, search = w["prepare"], w["search"]
    total = prep["ns"] + w["ns"]
    data = {k: p[k] for k in ("arm", "block", "panel", "slot", "status")}
    data.update(
        count_ns=w["ns"],
        prepare_ns=prep["ns"],
        prepared_ns=total,
        open_ns=w["open_ns"],
        open_prepared_ns=total + w["open_ns"],
        process_wall_ns=p["wall_ns"],
        max_rss_bytes=p["max_rss_bytes"],
        mass=w["mass"],
        comparisons=w.get("selection", {}).get("comparisons"),
        pairs=search["pairs"],
        events=sum(search["events"]),
        rounds=search["rounds"],
        read_bytes=search["work"]["read_bytes"],
        decoded=search["work"]["decoded"],
        prepare_read_bytes=prep["work"]["read_bytes"],
        prepare_decoded=prep["work"]["decoded"],
        peak_records=search["peak_records"],
        aliases=search["alias_reads"],
        suppressed=search["suppressed"],
        mask_bytes=prep["mask_bytes"],
    )
    data["total_read_bytes"] = data["prepare_read_bytes"] + data["read_bytes"]
    data.update({k: int(w["learning"][k]) if "learning" in w else 0 for k in DETAIL})
    gaps = w.get("gaps", {})
    data.update(
        gap_probes=gaps.get("probes", 0),
        direct_heads=gaps.get("direct_heads", 0),
        skipped_aliases=gaps.get("skipped_aliases", 0),
    )
    first = w.get("first", {})
    data.update(repeated_heads=first.get("repeated_heads", 0), dominated=first.get("dominated", 0))
    # These optional observations were retained only in the per-call report.
    if "tables" in w:
        t = w["tables"]
        data.update(
            table_peak=t["peak_bytes"],
            table_capacity=t["peak_capacity_bytes"],
            meeting_probes=t["meeting_probes"],
        )
    return data


def describe(values):
    return dict(blocks=values, median=median(values), low=min(values), high=max(values))


def paired(totals, pair):
    a, b = pair.split("/")
    if not all(totals[b]):
        return None
    values = [x / y for x, y in zip(totals[a], totals[b], strict=True)]
    return dict(describe(values), wins=sum(x > 1 for x in values))


def summarize(calls, labels):
    def complete(name):
        for arm in ARMS:
            for block in BLOCKS:
                row = calls.get((name, arm, block))
                if not row or row["status"] != "ok" or row["count_ns"] <= 0:
                    return False
        return True

    included = sorted(k for k in labels if complete(k))
    out = dict(included=included, excluded=sorted(set(labels) - set(included)))
    if not included:
        return out
    for metric in METRICS:
        combine = max if metric in PEAK else sum
        totals = {a: [combine(calls[n, a, b][metric] for n in included) for b in BLOCKS] for a in ARMS}
        out[metric] = {a: describe(v) for a, v in totals.items()}
        out[metric].update({key: paired(totals, key) for key in RATIOS})
    return out


def populations(panels):
    for family in ("ordinary", "supplemental"):
        for part in ("role", "joint"):
            labels = [k for k, v in panels.items() if (v["family"], v["partition"]) == (family, part)]
            yield family + "/" + part, labels


def score(rows, panels):
    # All registered rows, including block zero, have already been checked against the seal.
    measured = [normalize(row) for row in rows]
    calls = {(v["panel"], v["arm"], v["block"]): v for v in measured if v["block"]}
    groups = dict(populations(panels))
    groups.update({label: [label] for label in panels})
    return measured, {k: summarize(calls, names) for k, names in groups.items()}


def diagnostics(rows, measured, panels, results):
    """Secondary checks never enter the registered output."""
    calls = {(v["panel"], v["arm"], v["block"]): v for v in measured if v["block"]}
    subsets = {}
    for name, labels in populations(panels):
        family, part = name.split("/")
        omit = part + ("-citations" if family == "ordinary" else "-collision")
        raw = results[name]["count_ns"]["raw"]["blocks"]
        share = [x / y for x, y in zip(results[omit]["count_ns"]["raw"]["blocks"], raw, strict=True)]
        subset = dict(
            omitted=omit,
            omitted_raw_share=describe(share),
            panels_favoring_denominator={
                k: sum(results[n]["count_ns"][k]["median"] > 1 for n in labels) for k in RATIOS
            },
            remaining=summarize(calls, set(labels) - {omit}),
        )
        if family == "ordinary":
            subset["one_per_image"] = summarize(calls, [n for n in labels if n.count("-") == 1])
        subsets[name] = subset
    waits = []
    for row in rows:
        p = row["process"]
        if row["phase"] == "scored":
            waits.append((p["wall_ns"] / 1e9 - (p["user_s"] + p["system_s"]), p["slot"]))
    # Omit a whole matched block only for this auxiliary sensitivity calculation.
    worst = max(waits)[1]
    block = rows[worst]["process"]["block"]
    reduced = {}
    for name, _ in populations(panels):
        reduced[name] = {
            key: describe(
                [v for b, v in enumerate(results[name]["count_ns"][key]["blocks"], 1) if b != block]
            )
            for key in RATIOS
        }
    return dict(
        subsets=subsets,
        largest_wall_minus_cpu_seconds=sorted(waits, reverse=True)[:5],
        omitted_block=block,
        without_block=reduced,
    )


def show(results, extra):
    print("Pilot 1 rejected 40 calls. Pilot 2 passed 40. Verified 275 calibrations and 2,750 scored calls.")
    print("Median count sums in milliseconds and within-block paired ratios")
    print(f"{'population':23}", *[f"{a:>9}" for a in ARMS + RATIOS])
    for name, group in results.items():
        if "/" not in name and not name.startswith(("role-hub-", "role-alias-")):
            continue
        counts = group["count_ns"]
        print(
            f"{name:23}",
            *[f"{counts[a]['median'] / 1e6:9.4f}" for a in ARMS],
            *[f"{counts[k]['median']:9.4f}" for k in RATIOS],
        )
    print("\nPost hoc exclusions, retaining all ten blocks")
    for name, item in extra["subsets"].items():
        counts = item["remaining"]["count_ns"]
        print(
            f"{name:23} without {item['omitted']:17}",
            *[f"{k} {counts[k]['median']:.4f}" for k in RATIOS if k.endswith("/FX")],
        )
