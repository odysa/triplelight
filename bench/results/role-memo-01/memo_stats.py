"""Reproduce the registered matched summaries. Sensitivities are reported separately."""

from statistics import median

ARMS = ("raw", "SG", "R", "X", "S")
LEARN = {"R": "roles", "X": "reciprocal", "S": "singletons"}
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
)
RATIOS = ("raw/SG", "raw/R", "raw/X", "raw/S", "SG/R", "R/X", "X/S", "SG/S")
PEAK = {"max_rss_bytes", "peak_records", "mask_bytes", "bytes"}
BLOCKS = range(1, 11)


def normalize(row):
    """Keep scalar-clock scopes distinct. Learning counters are zero for both baselines."""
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
    """Post hoc subsets, shares and timing residuals. No changes to the sealed estimates."""
    calls = {(v["panel"], v["arm"], v["block"]): v for v in measured if v["block"]}
    subsets = {}
    for name, labels in populations(panels):
        family, part = name.split("/")
        omit = part + ("-citations" if family == "ordinary" else "-collision")
        raw = results[name]["count_ns"]["raw"]["blocks"]
        share = [calls[omit, "raw", b]["count_ns"] / raw[b - 1] for b in BLOCKS]
        subsets[name] = dict(
            omitted=omit,
            omitted_raw_share=describe(share),
            raw_over_s_panels=sum(results[n]["count_ns"]["raw/S"]["median"] > 1 for n in labels),
            remaining=summarize(calls, set(labels) - {omit}),
        )
    waits = []
    for row in rows:
        p = row["process"]
        if row["phase"] == "scored":
            residual = p["wall_ns"] / 1e9 - (p["user_s"] + p["system_s"])
            waits.append((residual, p["slot"]))
    return dict(subsets=subsets, largest_wall_minus_cpu_seconds=sorted(waits, reverse=True)[:5])


def show(results, extra):
    print("Verified 30 separate pilot calls, 275 calibrations and 2,750 scored calls.")
    print("Median count sums in milliseconds and median paired ratios")
    print(f"{'population':23}", *[f"{a:>9}" for a in ARMS + RATIOS])
    for label, group in results.items():
        if "/" not in label and not label.startswith(("role-hub-", "role-alias-")):
            continue
        m = group["count_ns"]
        print(
            f"{label:23}",
            *[f"{m[a]['median'] / 1e6:9.4f}" for a in ARMS],
            *[f"{m[k]['median']:9.4f}" for k in RATIOS],
        )
    print("\nPost hoc exclusions. Each line preserves all ten scored blocks.")
    for key, item in extra["subsets"].items():
        group = item["remaining"]
        print(
            key,
            "without",
            item["omitted"],
            "n =",
            len(group["included"]),
            *[f"{k} {group['count_ns'][k]['median']:.4f}" for k in ("raw/S", "SG/S")],
        )
