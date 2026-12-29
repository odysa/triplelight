"""Cross-check the native diagnostic records, the frozen forecasts and the 60-second ARQ audit."""

from collections import Counter
import csv
from decimal import Decimal
import json

from frozen import ARQ, HERE, pinned, require

FIELDS = ("arms candidates rows active_peak depth_peak bucket_peak stack_full domain_complete "
          "count_seeks fill_seeks edge_seeks order_seeks id_bytes id_peak_bytes fresh_bytes "
          "stack_bytes scc_bytes output_bytes component_peak_bytes").split()
TARGETS = {"EJ": "bucket_peak", "EM": "edge_seeks"}
APIS = {"ids": "rust", "http": "http"}
PROFILES = ("stress", "nested", "ordinary")


def scoreboard(b, tables):
    """Recover the fresh native comparison summary, including case and request denominators."""
    coverage = json.loads(tables["coverage.json"])
    refs = list(csv.DictReader(tables["references.tsv"].decode().splitlines(), delimiter="\t"))
    scores = {}
    for profile in PROFILES:
        failures = sum(api.get("memory_limit", 0) for api in coverage[profile].values())
        calls = Counter(memory_limit=failures) if failures else Counter()
        categories = {}
        for item in refs:
            if item["profile"] != profile:
                continue
            if item["jena_status"] == "timeout":
                category, result = "timeout", "no_ARQ_reference"
            elif item["policy"] == "ordered":
                require(item["same_jena_order"] == "True", "ordered reference")
                category = result = "sequence"
            elif item["same_jena_bag"] == "True":
                category = result = "same_bag"
            else:
                require(item["policy"] == "slice", "unexpected bag difference")
                category = result = "legal_other_subset"
            name = item["case"]
            require(categories.setdefault(name, category) == category, "varying comparison")
            for api, label in APIS.items():
                n = int(item[api + "_calls"])
                if n:
                    calls[label + "_" + result] += n
        require(sum(calls.values()) == b.plan["assigned"][profile], "strict call population")
        variant = "mapped" if profile == "nested" else "direct"
        require(set(categories) == set(b.arq[profile][variant]["queries"]), "strict case population")
        scores[profile] = dict(calls=calls, planned=len(categories), reference=Counter(categories.values()))
    require(b.p.wire(scores) == pinned(HERE / "arq60.json", ARQ), "strict ledger drift")


def check_forecast(b, profile, row, model, hypothesis):
    """Classify the kind of evidence. Matching an absent marker gives no mechanism credit."""
    arm, event, verdict = row["arm"], row["event"], row["verdict"]
    if b.pair == "EJ" and (profile == "ordinary" or arm not in b.pair):
        require(hypothesis is None, "unregistered forecast")
        return "none"
    require(hypothesis and hypothesis["supported"] and hypothesis["observed"] == bool(event),
            "hypothesis drift")
    if b.pair == "EM":
        require(hypothesis["predicted_verdict"] == verdict
                and hypothesis["predicted_trace"] == bool(event), "predicted outcome")
        if not event:
            require(arm in "UW" or model is None, "missing modeled marker")
            return "refusal" if verdict == "memory_limit" else "absent"
    require(hypothesis["direct"] and verdict == "match" and event["status"] == "accepted",
            "direct forecast")
    if b.pair == "EJ" and profile == "stress":
        return "admission"
    expected = model[arm]
    details = row["interpretation"]
    require(expected == details["prediction"] and details["matches_model"], "revised prediction")
    observable = set(event) & set(expected)
    require(observable == details["observed_minus_predicted"].keys()
            and all(event[k] == expected[k] for k in observable), "physical marker mismatch")
    return "numeric"


def probes(b, profile, section, events):
    target = TARGETS[b.pair]
    candidate = b.pair[1]
    rows = []
    seen = set()
    for row in section["probe_deltas"]:
        api, name = key = row["api"], row["case"]
        require(key not in seen and row["both_match"] and row["compared"] == candidate,
                "paired diagnostic identity")
        seen.add(key)
        e, x = (events[api, arm, name] for arm in b.pair)
        d = x[target] - e[target]
        forecast = row["predicted_bucket_delta" if candidate == "J" else "predicted_edge_delta"]
        require({k for k in e if e[k] != x[k]} <= {target} and d == row["delta"][target] <= 0,
                "unmatched physical marker")
        require((forecast is None and b.pair == "EJ" and profile != "nested")
                or (forecast == d and row["signature_matches"]), "paired forecast changed")
        rows.append([profile, api, name, candidate, target, e[target], x[target], d, forecast,
                     e["bucket_peak"], x["bucket_peak"], e["edge_seeks"], x["edge_seeks"],
                     row["delta"]["total"], row["delta"]["component_peak_bytes"]])
    require({(api, case) for api, _, case in events} == seen and len(events) == 2 * len(seen),
            "all direct markers paired")
    return rows


def diagnostics(b, samples, results):
    model = json.loads((b.kit / "predictions.json").read_bytes())
    paired, records, failed = [], [], []
    scores = {}
    for profile in PROFILES:
        section = results[profile]
        forecast = {(x["api"], x["arm"], x["case"]): x for x in section["hypotheses"]}
        counters = scores[profile] = Counter()
        markers = {}
        for row in section["diagnostic"]:
            api, arm, name = key = row["api"], row["arm"], row["case"]
            raw = samples[profile, api, "diagnostic", arm, 0, name]
            rec = raw["record"]
            event = row["event"] or {}
            kind = check_forecast(b, profile, row, model.get(name), forecast.pop(key, None))
            counters[kind] += 1
            if event:
                require(set(event) == set(FIELDS) | {"status", "mode"} and key not in markers,
                        "distinct diagnostic marker")
                markers[key] = event
            prefix = [profile, row["job"], api, arm, name, row["status"], row["verdict"]]
            require(row["status"] == rec["status"], "status drift")
            records.append([*prefix, kind, event.get("status"), *[event.get(k) for k in FIELDS]])
            if row["verdict"] != "match":
                failed.append([*prefix, rec.get("http_status"), rec.get("failure_body"),
                               rec[api + "_ns"], raw["wall"]])
        require(not forecast, "unobserved hypothesis")
        paired.extend(probes(b, profile, section, markers))
    require(len(records) == 424 and len(paired) == 132, "marker census")
    pressure = {(api, arm, name) for api in APIS for arm in "UW"
                for name in ("cap65535", "cap65536", "wide40960", "wide64")}
    require({(api, arm, name) for family, _, api, arm, name, status, verdict, *_ in failed
             if family == "stress" and status == verdict == "memory_limit"} == pressure,
            "missing pressure failure")
    require(len(failed) == sum(len(v["failures"]) for v in results.values()) == 16,
            "failure count")
    tsv = b.metrics.tsv
    prefix = "profile job api arm case status verdict "
    return {
        "forecasts.json": b.p.wire(scores),
        "diagnostics.tsv": tsv(prefix + "forecast decision " + " ".join(FIELDS), records),
        "failures.tsv": tsv(prefix + "http_code error_sha256 native_ns wall_ns", failed),
        "probes.tsv": tsv("profile api case arm target before after delta forecast_delta "
                          "E_bucket_peak arm_bucket_peak E_edge_seeks arm_edge_seeks "
                          "total_seek_delta component_peak_bytes_delta", paired),
    }


def block_ratios(b, results):
    rows = []
    for profile in ("nested", "ordinary"):
        for window, panel in sorted(results[profile]["timing"].items()):
            api, phase = window.split("_")
            for clock, figures in sorted(panel["overall"]["clocks"].items()):
                for comparison in sorted(figures["ratio"]):
                    ref, arm = comparison.split("_over_")
                    totals = figures["block_totals_ns"]
                    blocks = zip(totals[ref], totals[arm], strict=True)
                    for block, (before, after) in enumerate(blocks, start=1):
                        factor = Decimal(before) / Decimal(after)
                        rows.append([profile, api, phase, clock, ref, arm, block, before, after,
                                     f"{factor:.9f}", int(before < after)])
    require(len(rows) == 320, "all clock and control blocks")
    return b.metrics.tsv("profile api pass clock ref arm block ref_ns arm_ns ref_over_arm loss", rows)


def derive(b, data, report):
    samples, workers = b.metrics.readings(data["sessions"])
    require(len(samples) == 2984 and len(workers) == 116, "record census")
    results = report["results"]
    _, files = b.metrics.timed(samples, results)
    files["pairs.tsv"] = block_ratios(b, results)
    files["workers.tsv"] = b.metrics.tsv(
        "profile job api arm block requests ready_ns lifetime_ns peak_rss_bytes exit", workers)
    files["strata.tsv"] = b.analysis.effects(b, results)
    files.update(diagnostics(b, samples, results))
    files.update(b.validate.strict_checks(b, data))
    scoreboard(b, files)
    return files
