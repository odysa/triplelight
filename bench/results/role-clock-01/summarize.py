"""Matched block sums and sensitivity subsets. Calibration rows never enter the estimates."""

from statistics import median

LABELS = {"raw": "R", "immediate": "I", "guarded": "G"}
PEAK = {"max_rss_bytes", "mask_bytes", "peak_records"}


def metrics(row):
    p, w = row["process"], row["worker"]
    prep, search = w["prepare"], w["search"]
    prepared = w["ns"] + prep["ns"]
    return dict(
        count_ns=w["ns"],
        prepare_ns=prep["ns"],
        prepared_ns=prepared,
        open_ns=w["open_ns"],
        open_prepared_ns=w["open_ns"] + prepared,
        process_wall_ns=p["wall_ns"],
        max_rss_bytes=p["max_rss_bytes"],
        events=sum(search["events"]),
        rounds=search["rounds"],
        decoded=search["work"]["decoded"],
        prepare_decoded=prep["work"]["decoded"],
        read_bytes=search["work"]["read_bytes"],
        prepare_read_bytes=prep["work"]["read_bytes"],
        peak_records=search["peak_records"],
        total_read_bytes=search["work"]["read_bytes"] + prep["work"]["read_bytes"],
        mask_bytes=prep["mask_bytes"],
        aliases=search["alias_reads"],
        suppressed=search["suppressed"],
    )


def summarize(values):
    return dict(median=median(values), low=min(values), high=max(values), blocks=values)


def populations(panels, study, blocks):
    for label in panels:
        yield label, [label], blocks
    for family in ("ordinary", "supplemental"):
        for part in ("role", "joint"):
            name = family + "/" + part
            labels = [k for k, v in panels.items() if (v["family"], v["partition"]) == (family, part)]
            yield name, labels, blocks
            omit = "-collision" if family == "supplemental" else "-citations"
            yield name + "/no" + omit, [k for k in labels if not k.endswith(omit)], blocks
            if name == "ordinary/role":
                yield name + "/one-per-image", [k for k in labels if k.count("-") == 1], blocks
                yield (
                    name + "/no-YAGO",
                    [k for k in labels if "compact" not in k and "expanded" not in k],
                    blocks,
                )
            if name == "ordinary/joint" and study == "stream":
                yield name + "/no-b5", labels, [b for b in blocks if b != 5]


def group(data, labels, blocks, arms, pairs):
    result = {}
    for field in data[labels[0], "R", 1]:
        op = max if field in PEAK else sum
        values = {a: [op(data[n, a, b][field] for n in labels) for b in blocks] for a in arms}
        row = {a: summarize(v) for a, v in values.items()}
        for key in pairs:
            a, b = key.split("/")
            ratios = [x / y for x, y in zip(values[a], values[b]) if y]
            row[key] = None
            if len(ratios) == len(blocks):
                row[key] = dict(summarize(ratios), wins=sum(v > 1 for v in ratios))
        result[field] = row
    return dict(panels=labels, blocks=blocks, metrics=result)


def campaign(rows, panels, study):
    stream = study == "stream"
    blocks = list(range(1, 11 if stream else 7))
    arms = ["R", "I", "G"] + (["SI", "SG"] if stream else [])
    pairs = ["R/G", "I/G"] + (["R/SG", "SI/SG", "G/SG", "I/SI"] if stream else ["R/I"])
    data, residuals = {}, []
    for row in rows:
        if row["calibration"]:
            continue
        p = row["process"]
        arm = LABELS.get(p["arm"], p["arm"])
        data[p["panel"], arm, p["block"]] = metrics(row)
        residuals.append((p["wall_ns"] / 1e9 - (p["user_s"] + p["system_s"]), p["slot"]))
    groups = {
        name: group(data, names, selected, arms, pairs)
        for name, names, selected in populations(panels, study, blocks)
    }
    return dict(
        scored=len(data),
        calibration=len(rows) - len(data),
        arms=arms,
        ratios=pairs,
        largest_wall_minus_cpu_seconds=sorted(residuals, reverse=True)[:3],
        groups=groups,
    )


def report(rows, panels):
    return {
        key: campaign([r for r in rows if r["campaign"] == key], panels, key) for key in ("guard", "stream")
    }


def show(results):
    print("Verified both capture seals and all registered answers and counters.")
    for study, result in results.items():
        print(f"\n{study}   {result['scored']} scored   {result['calibration']} calibration")
        print("Medians of count times in ms, then paired ratios. Rows with a suffix are post hoc subsets.")
        print(f"{'population':34}", *[f"{a:9}" for a in result["arms"] + result["ratios"]])
        for label, row in result["groups"].items():
            if "/" not in label and not label.startswith(("role-alias-", "role-hub-")):
                continue
            m = row["metrics"]["count_ns"]
            print(
                f"{label:34}",
                *[f"{m[a]['median'] / 1e6:9.4f}" for a in result["arms"]],
                *[f"{m[k]['median']:9.4f}" for k in result["ratios"]],
            )
        print("Ordinary role ratios including preparation")
        m = result["groups"]["ordinary/role"]["metrics"]["prepared_ns"]
        for k in result["ratios"]:
            print(f"{k:6} {m[k]['median']:.4f} [{m[k]['low']:.4f}, {m[k]['high']:.4f}]")
