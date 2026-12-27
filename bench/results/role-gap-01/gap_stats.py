"""Registered block totals for the four guarded policies and their raw baseline."""

from statistics import median

# Factors are traversal (Stream or Gaps) and reciprocal learning (off or on).
DESIGN = {
    "raw": ("Raw", False),
    "SG": ("Stream", False),
    "X": ("Stream", True),
    "G": ("Gaps", False),
    "GX": ("Gaps", True),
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
    "gap_probes",
    "skipped_aliases",
    "direct_heads",
)
RATIOS = ("raw/SG", "raw/X", "raw/G", "raw/GX", "SG/X", "SG/G", "X/GX", "G/GX", "SG/GX")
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


def interaction(counts):
    """Post hoc multiplicative interaction. First divide matched time ratios inside each block."""
    gap_without_cache = counts["SG/G"]["blocks"]
    gap_with_cache = counts["X/GX"]["blocks"]
    return describe([x / y for x, y in zip(gap_without_cache, gap_with_cache, strict=True)])


def diagnostics(rows, measured, panels, results):
    """Keep these secondary analyses separate from the registered report and its digest."""
    calls = {(v["panel"], v["arm"], v["block"]): v for v in measured if v["block"]}
    contrasts = {}
    for name, labels in populations(panels):
        family, part = name.split("/")
        omitted = part + ("-citations" if family == "ordinary" else "-collision")
        counts = results[name]["count_ns"]
        shares = [
            x / y
            for x, y in zip(
                results[omitted]["count_ns"]["raw"]["blocks"], counts["raw"]["blocks"], strict=True
            )
        ]
        contrast = dict(
            interaction=interaction(counts),
            panel_wins={k: sum(results[n]["count_ns"][k]["median"] > 1 for n in labels) for k in RATIOS},
            omitted=omitted,
            omitted_raw_share=describe(shares),
            remaining=summarize(calls, set(labels) - {omitted}),
        )
        if family == "ordinary":
            contrast["one_per_image"] = summarize(calls, [n for n in labels if n.count("-") == 1])
        contrasts[name] = contrast
    residuals = []
    for row in rows:
        if row["phase"] == "scored":
            p = row["process"]
            elapsed = p["wall_ns"] / 1e9 - (p["user_s"] + p["system_s"])
            residuals.append((elapsed, p["slot"]))
    return dict(contrasts=contrasts, largest_wall_minus_cpu_seconds=sorted(residuals, reverse=True)[:5])


def show(results, extra):
    print("Verified 40 pilot calls, 275 calibrations and 2,750 scored calls.")
    print("Median count sums in milliseconds and matched ratios")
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
    print("\nPost hoc interaction (SG/G)/(X/GX) on full groups and raw/GX after the named exclusion")
    for name, item in extra["contrasts"].items():
        cross = item["interaction"]
        sub = item["remaining"]["count_ns"]["raw/GX"]
        print(
            f"{name:23} {cross['median']:.4f} [{cross['low']:.4f}, {cross['high']:.4f}]",
            f"without {item['omitted']:17} raw/GX {sub['median']:.4f} ({sub['wins']}/10)",
        )
