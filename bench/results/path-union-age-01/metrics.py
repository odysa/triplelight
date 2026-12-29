"""Independent arithmetic from integer request clocks, with all paired losses."""

from decimal import Decimal, localcontext
from math import isclose, prod
from capture import require

APIS = ("ids", "http")
PASSES = ("first", "repeat")
PANELS = tuple(f"{a}_{p}" for a in APIS for p in PASSES)
PROFILES = ("nested", "ordinary")


def tsv(header, rows):
    def cell(v):
        if v is None:
            return "-"
        text = str(v)
        require(not any(c in text for c in "\r\n\t"), "TSV cell")
        return text

    columns = header.split()
    lines = ["\t".join(columns)]
    for row in rows:
        require(len(row) == len(columns), "TSV width")
        lines.append("\t".join(map(cell, row)))
    return ("\n".join(lines) + "\n").encode()


def rates(before, after):
    """Aggregate the eight ratios without relying on the system logarithm."""
    require(len(before) == len(after) == 8 and min(*before, *after) > 0, "paired denominator")
    a, b = prod(before), prod(after)
    with localcontext() as ctx:
        ctx.prec = 50
        gm = (Decimal(a) / Decimal(b)).sqrt().sqrt().sqrt()
        pct = (1 / gm - 1) * 100
    return gm, pct, int(a < b), sum(x < y for x, y in zip(before, after, strict=True))


def distribution(values, official):
    values = sorted(values)
    n, total = len(values), sum(values)
    quantiles = [values[(q * n + 99) // 100 - 1] for q in (50, 95, 99)]
    require((n, total) == (official["count"], official["sum_ns"])
            and quantiles == [official[f"p{p}_ns"] for p in (50, 95, 99)], "nearest ranks")
    qps = Decimal(n * 10**9) / total
    require(isclose(float(qps), official["serial_qps"], rel_tol=2e-15), "serial request rate")
    return [n, total, *quantiles, f"{qps:.6f}"]


def readings(sessions):
    samples, workers = {}, []
    for family, jobs in sessions.items():
        for job in jobs:
            arm, api = job["arm"], job["api"]
            workers.append([family, job["name"], api, arm, job["block"], len(job["calls"]),
                            job["ready"] - job["enter"], job["leave"] - job["enter"],
                            job["rss"], job["rc"]])
            for call in job["calls"]:
                key = family, api, call["phase"], arm, job["block"], call["case"]
                require(key not in samples, "duplicate observation")
                samples[key] = call
    return samples, workers


def timed(samples, results):
    cells, contrasts, blocks, clocks, summary = [], [], [], [], {}
    strata = []
    for family in PROFILES:
        for panel in PANELS:
            table = results[family]["timing"][panel]
            api, phase = panel.split("_")
            keys = [family, api, phase]
            names = sorted(table["cases"])
            axes = table["overall"]["clocks"]
            values = {}
            for arm in sorted(table["overall"]["by_arm"]):
                for axis in ("native", "wall"):
                    matrix = {}
                    for label in names:
                        series = []
                        for block in range(1, 9):
                            call = samples[family, api, phase, arm, block, label]
                            series.append(call["record"][api + "_ns"] if axis == "native" else call["wall"])
                        matrix[label] = series
                    totals = list(map(sum, zip(*matrix.values(), strict=True)))
                    require(totals == axes[axis]["block_totals_ns"][arm], "timing totals")
                    pooled = [v for group in matrix.values() for v in group]
                    stats = distribution(pooled, axes[axis]["latency"][arm])
                    blocks.append([*keys, arm, axis, *totals])
                    clocks.append([*keys, arm, axis, *stats])
                    if axis == "native":
                        values[arm] = matrix
            for pair, ratios in sorted(axes["native"]["ratio"].items()):
                ref, arm = pair.split("_over_")
                sums = axes["native"]["block_totals_ns"]
                gm, change, _, losses = rates(sums[ref], sums[arm])
                require(isclose(float(gm), ratios["gm"], rel_tol=4e-15), "ratio by block")
                slower = []
                pair_losses = 0
                for label in names:
                    left, right = values[ref][label], values[arm][label]
                    ratio, pct, loss, count = rates(left, right)
                    recorded = table["cases"][label]["clocks"]["native"]["ratio"][pair]["gm"]
                    require(isclose(float(ratio), recorded, rel_tol=4e-15), "ratio by case")
                    if loss:
                        slower.append(label)
                    pair_losses += count
                    cells.append([*keys, ref, arm, label, sum(left), sum(right), f"{ratio:.9f}",
                                  f"{pct:+.6f}", loss, count])
                worst = table["worst_native"][pair]
                require(slower == sorted(x["case"] for x in worst["all_losses"]), "loss coverage")
                contrasts.append([*keys, ref, arm, f"{gm:.9f}", f"{change:+.6f}", losses,
                                  len(slower), len(names), pair_losses, 8 * len(names), worst["case"]])
                for group, row in sorted(table["strata"].items()):
                    figures = row["clocks"]["native"]
                    totals = {}
                    for x in (ref, arm):
                        terms = [values[x][name] for name in row["queries"]]
                        totals[x] = list(map(sum, zip(*terms, strict=True)))
                        require(totals[x] == figures["block_totals_ns"][x], "stratum totals")
                    factor, delta, _, count = rates(totals[ref], totals[arm])
                    forecast = figures["ratio"][pair]["gm"]
                    require(isclose(float(factor), forecast, rel_tol=4e-15), "stratum speed ratio")
                    strata.append([*keys, ref, arm, group, len(row["queries"]), sum(totals[ref]),
                                   sum(totals[arm]), f"{factor:.9f}", f"{delta:+.6f}", count])
                    if ref == "G":
                        summary[group, panel] = dict(ratio=factor, pct=delta, blocks=count)
                if ref == "G":
                    summary[family, panel] = dict(ratio=gm, pct=change, cases=len(names),
                                                  losses=len(slower), pairs=pair_losses, blocks=losses)
    return summary, {
        "strata.tsv": tsv("profile api pass ref arm group cases ref_ns arm_ns ref_over_arm_gm "
                          "change_pct slower_blocks", strata),
        "cases.tsv": tsv("profile api pass ref arm case ref_ns arm_ns ref_over_arm_gm change_pct "
                         "loss slower_blocks", cells),
        "contrasts.tsv": tsv("profile api pass ref arm ref_over_arm_gm change_pct slower_blocks "
                             "slower_cases cases slower_requests requests worst_case", contrasts),
        "blocks.tsv": tsv("profile api pass arm clock " + " ".join(f"b{i}_ns" for i in range(1, 9)), blocks),
        "clocks.tsv": tsv("profile api pass arm clock n sum_ns p50_ns p95_ns p99_ns serial_qps", clocks),
    }


def diagnostic(samples, results, corrected):
    diagnostics, failed, forecasts, probes = [], [], [], []
    fields = ("arms candidates rows active_peak depth_peak bucket_peak stack_full domain_complete "
              "count_seeks fill_seeks edge_seeks order_seeks id_bytes id_peak_bytes fresh_bytes "
              "stack_bytes scc_bytes output_bytes component_peak_bytes").split()
    for profile in ("stress", "nested", "ordinary"):
        section = results[profile]
        for row in section["diagnostic"]:
            api, arm, label = row["api"], row["arm"], row["case"]
            raw = samples[profile, api, "diagnostic", arm, 0, label]
            record, event = raw["record"], row["event"] or {}
            identifiers = [profile, row["job"], api, arm, label]
            state = [row["status"], row["verdict"], event.get("status", "unavailable")]
            diagnostics.append([*identifiers, *state, *[event.get(k) for k in fields]])
            if row["verdict"] != "match":
                failed.append([*identifiers, *state, event.get("stack_full"), record.get("http_status"),
                               record.get("failure_body"), record[api + "_ns"], raw["wall"]])
            if profile == "nested":
                details = row["interpretation"]
                model = details["prediction"]
                observed = ("edge_seeks", "fill_seeks", "order_seeks", "active_peak", "depth_peak")
                pairs = [v for key in observed for v in (model[key], event[key])]
                forecasts.append([api, arm, label, model["logical"], model["early"], model["outsiders"],
                                  *pairs, int(details["matches_model"]), corrected[label]])
        for row in section["probe_deltas"]:
            d = row["delta"]
            probes.append([profile, row["api"], row["case"], row["compared"], d["edge_seeks"],
                           row["predicted_edge_delta"], d["total"], d["bucket_peak"], d["active_peak"],
                           d["depth_peak"], d["component_peak_bytes"], int(row["both_match"])])
    pressure = {(api, arm, name) for api in APIS for arm in "UW"
                for name in ("cap65535", "cap65536", "wide40960", "wide64")}
    require({(row[2], row[3], row[4]) for row in failed
             if row[0] == "stress" and row[5] == row[6] == "memory_limit"} == pressure,
            "unexpected refusal")
    require(len(failed) == sum(len(v["failures"]) for v in results.values()) == 16,
            "all failures retained")
    require(len(diagnostics) == 424 and len(forecasts) == 168 and len(probes) == 132,
            "diagnostic coverage")
    return {
        "diagnostics.tsv": tsv("profile job api arm case status verdict decision " + " ".join(fields),
                               diagnostics),
        "failures.tsv": tsv("profile job api arm case status verdict decision stack_full http_code "
                            "error_sha256 native_ns wall_ns", failed),
        "forecasts.tsv": tsv("api arm case model_logical model_early model_outsiders "
                             "model_edge_seeks edge_seeks model_fill_seeks fill_seeks model_order_seeks "
                             "order_seeks model_active active model_depth depth match posthoc_fill", forecasts),
        "probes.tsv": tsv("profile api case arm delta_edge_seeks model_delta_edge_seeks delta_all_seeks "
                          "delta_bucket_peak delta_active_peak delta_depth_peak delta_component_peak_bytes "
                          "both_match", probes),
    }


def tables(data, corrected):
    samples, workers = readings(data["sessions"])
    results = data["report"]["results"]
    summary, files = timed(samples, results)
    files.update(diagnostic(samples, results, corrected))
    files["workers.tsv"] = tsv("profile job api arm block requests ready_ns lifetime_ns "
                               "peak_rss_bytes exit", workers)
    return summary, files
