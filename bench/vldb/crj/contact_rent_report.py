"""Audit and render the delayed-index local YAGO and generated proof studies."""

import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from contact_activation_report import comparisons, latencies
from contact_demo import checksum, require, shape_bounds
import contact_rent as grid
import contact_rent_edges as broad
import contact_rent_yago as study
from contact_report import table
import contact_yago_metrics as metrics
import contact_yago_timing as timing

DIGESTS = {
    "retry": "16565f7a0b9f63d704324289989f8b0a0de24f1a9cabc08b25b24f670169d531",
    "degrees": "90e5365e770e63d83336a7a775aa120a9005c6359dd2cd6207a2143ef935ee40",
    "ledger": "d3947bbb8a881b1d5885dcc9ffd528cf538e8139ac717a25002d15197ca0ac3b",
    "times": "19fcc1098da139f3a1309e97bd7d1b3f4c698fba33a14e767d50680ea9fd5197",
    "grid": "4a4208daaf2f6ac01796915c0c9a44db3ff38df6665e3db87cb0731bf396472a",
}


def receipt(root, key):
    path = root / (key + ".json.gz")
    require(checksum(path.read_bytes()) == DIGESTS[key], "unregistered receipt")
    return study.read(path)


def choices(data):
    results = Counter()
    for r in data["rows"]:
        if r["call"] or r["mode"] != "ids" or r["status"] != "ok" or not r["factor_path"]:
            continue
        (d,) = r["dispatch_path"]
        if "rent_state" in d:
            results[r["sweep"], r["plan"], d["rent_state"]] += 1
    for key, count in sorted(results.items()):
        yield *key, count


def failures(rows):
    missing = Counter(
        (r["name"], r["frame"], r["sweep"], r["arm"], r["mode"], r["status"])
        for r in rows
        if r["status"] != "ok"
    )
    for key, count in sorted(missing.items()):
        yield *key, count


def tariffs(rows):
    groups = defaultdict(dict)
    for row in rows:
        if row["status"] == "ok":
            groups[row["name"], row["sweep"], row["frame"]][row["arm"]] = row["dispatch"][0]
    for (name, sweep, frame), group in sorted(groups.items()):
        best = shape_bounds(name)
        events = next(iter(group.values()))["events"]
        arms = [group.get(key, {}) for key in study.ARMS]
        d = arms[-1]
        yield (
            name,
            sweep,
            frame,
            best,
            events,
            f"{events / best:.4f}",
            *(r.get("pairs", "—") for r in arms),
            d.get("rent_state", "—"),
            d.get("rent_rows", "—"),
            d.get("peak_bytes", "—"),
        )


def directions(data):
    samples = defaultdict(list)
    for r in data["rows"]:
        if r["plan"] == "contact-rent":
            samples[r["name"]].append(r)
    for ref in data["meta"]["requests"]:
        rows = samples[ref["name"]]
        selected = next(
            r for r in rows if r["sweep"] == "row" and r["mode"] == "ids" and not r["call"]
        )
        (d,) = selected["dispatch_path"]
        typed = sum(r["status"] == "ok" for r in rows)
        yield (
            ref["name"],
            ref["sources"] * ref["targets"],
            ref["distinct"],
            ref["scalar"],
            typed,
            len(rows),
            selected["status"],
            d["events"],
            d["pairs"],
            d["peak_bytes"],
        )


def report(root):
    ledger, times, panel, extra = (receipt(root, k) for k in ("ledger", "times", "grid", "degrees"))
    require(checksum((root / "scope.json").read_bytes()) == broad.SCOPE, "wrong scope receipt")
    degrees = broad.verify(extra)
    retries = receipt(root, "retry")
    recovered = broad.verify(retries)
    outcomes = study.verify(ledger)
    signals = timing.verify(times, ledger, study.PANEL)
    trials = list(metrics.trials(times, metrics.panels(ledger), study.ARMS))
    synthetic = grid.verify(panel)
    require(
        all(
            ledger["meta"][k] == panel["meta"][k]
            for k in ("source", "tree", "compiler", "binaries")
        ),
        "different workers across panels",
    )
    print("# Delayed rank-index construction\n")
    print(f"Measured worker `{study.SOURCE}`. Both panels used the same binaries.")
    print("All attempted calls appear in the receipts, including retries and warmups.\n")
    table("Archive SHA-256".split(), [(k + ".json.gz", v) for k, v in DIGESTS.items()])
    print("\n## Compact YAGO\n")
    print(f"Typed agreements {outcomes.get('ok', 0):,} of {sum(outcomes.values()):,} diagnostics.")
    print(f"Warm protocol agreements {signals.get('ok', 0):,} of {sum(signals.values()):,} calls.")
    print("The diagnostic denominator includes unsupported labels and two calls per label.\n")
    table(
        "Mode Plan Sweep Attempts Typed Memory Timeout Memory-labels Timeout-labels".split(),
        metrics.outcomes(ledger, study.PANEL),
    )
    print("\n### First embedded diagnostic per eligible label\n")
    print("Counts are field observations on the first ID request, separated by requested sweep.\n")
    table("Sweep Plan Choice Labels".split(), choices(ledger))
    print(
        "\nScheduler time sums nanoseconds. Promotions and charged peak bytes are per-query maxima."
    )
    print("Missing rank counters contribute zero.\n")
    table(
        "Panel Sweep Plan Labels Cells Scanned Events Edges Scheduler Checks Alternations Promotions Peak-B".split(),
        metrics.work(ledger),
    )
    print("\n### Mirrored warm requests\n")
    print("Request clocks in ms exclude warmups. Common requires all plans to finish without")
    print("restart for the whole label and sweep on that surface. Rate counts successes")
    print("per timed wall second, including failed requests.\n")
    table(
        "Panel Mode Sweep Plan Attempts Typed Common Rate p50 p95 p99".split(),
        metrics.latency(trials),
    )
    print("\nLeft median divided by right median across four requests per label-block.")
    print("Values above one favor the right. Each block column is a geometric mean.")
    print("Worst gives the minimum ratio. Losses count slower right-hand label-blocks.\n")
    table(
        "Panel Mode Sweep Left Right Block0 Block1 Losses Total Worst Label/block".split(),
        metrics.contrasts(trials, study.ARMS, tuple(combinations(study.ARMS, 2))),
    )

    print("\n## Structural follow-up on compact YAGO\n")
    print(f"Capacity-two screening ledger `{broad.SCOPE}`. The two surviving predicates were")
    print("tested on all four directions of the endpoint degree factors. Distinct counts")
    print("the reachable endpoint pairs and COUNT includes both endpoint degrees.")
    print(
        f"Typed agreements {degrees['ok']} of {sum(degrees.values())} attempts under the original caps.\n"
    )
    table(
        "Mode Plan Sweep Attempts Typed Memory Timeout Memory-labels Timeout-labels".split(),
        metrics.outcomes(extra, study.PANEL),
    )
    print("\nThe table below isolates delayed conversion. Events, visits and charged peak")
    print("refer to the first embedded row-sweep request. They are partial on failure.")
    print("COUNT and distinct are direct references even for failed queries.\n")
    table(
        "Query Cells Distinct COUNT Typed Attempts First-status Events Visits Peak-B".split(),
        directions(extra),
    )

    print("\n### Separate 256 MiB repeat of every failed degree attempt\n")
    print(
        f"Recovered {recovered.get('ok', 0)} of {sum(recovered.values())} requests. The 128 MiB denominator stays fixed.\n"
    )
    table(
        "Query Cells Distinct COUNT Typed Attempts First-status Events Visits Peak-B".split(),
        directions(retries),
    )
    print()
    table(
        "Mode Plan Sweep Attempts Typed Memory Timeout Memory-labels Timeout-labels".split(),
        metrics.outcomes(retries, study.PANEL),
    )

    print("\n## Generated V6 shared POS controls\n")
    rows = panel["rows"]
    print(f"Recorded {synthetic['attempts']:,} requests. Each fresh process handled two calls.")
    print("A fresh process can still benefit from warm filesystem pages.\n")
    table(
        "Surface Call Plan Attempts Typed Failed Rate Common p50 p95 p99 Scheduler50 Scheduler95".split(),
        latencies(rows, study.ARMS),
    )
    print("\nRequest and scheduler times above are in ms for common successes on all four arms.")
    print("Rate uses typed completions per wall second, retaining time spent on failures.")
    print("Below, ratios divide `contact-rent` by the baseline for each matched successful")
    print("request. A ratio above one means the delayed plan took longer.\n")
    table(
        "Mode Baseline Recovered Lost Matched Slower Median Worst".split(),
        comparisons(rows, study.ARMS, "contact-rent"),
    )
    print("\n### All failed attempts\n")
    table("Shape Frame Sweep Plan Mode Outcome Attempts".split(), failures(rows))
    print("\n### Events, explicit pairs and delayed upgrades\n")
    print("Every available successful plan for each case agrees on paid events.")
    print("The four plan columns give explicit pair counts. The last three columns")
    print("record the delayed decision, completed row boundary and charged peak bytes.")
    print("A dash marks an arm with no successful observation for that cell.\n")
    table(
        "Shape Sweep Frame OPT E E/OPT Linked Immediate Forecast Delayed State Rows Peak-B".split(),
        tariffs(rows),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    report(parser.parse_args().directory)
