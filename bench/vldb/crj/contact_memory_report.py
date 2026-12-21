"""Checked comparisons for memory-bounded native contact joins."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median

from contact_activation_report import quantile
from contact_demo import checksum, require
import contact_memory as experiment
import contact_memory_units as units
import contact_memory_weighted as weighted
from contact_rent_yago import read
from contact_report import table
import contact_yago as study

DIGESTS = {
    "units.json.gz": "1eafbf88abe7d65c811585ff407204b3f514f50be2a6873b4991089aaf24cfa6",
    "weighted.json.gz": "d763f1ee70a824d36c81543d44616c83fdf18cacd5437b178e86cffa8f6df1bf",
    "opening-pilot.json": "ddd8430d47c51248e6357ecce172f273c6690c027e3737728bf4222e133743be",
    "classes.json.gz": "673823ad655166be8baac8a03551c863ea8371dcaa59142fe482a9b965bba126",
    "degree-128.json.gz": "98fb970a7838fd0fbda5ffe91e2ffe4b74a952c4e787f48fb3129cb2bd1d64a7",
    "degree-64.json.gz": "3cefa4b9865306777d512ef10f98f7b4753e5db50d021797d84479b6538f862d",
}


def load(root, name):
    path = root / name
    require(checksum(path.read_bytes()) == DIGESTS[name], "changed source archive")
    return read(path) if name.endswith(".gz") else json.loads(path.read_bytes())


def pilot(data):
    require("contact_index_declined" in data["assertion"], "different pilot failure")
    require([row["cap"] for row in data["attempts"]] == [16 << 20, 18568], "different pilot cuts")
    for item in data["attempts"]:
        d = item["receipt"]
        require(
            not d["contact_index_declined"]
            and d["peak_bytes"] == 18568
            and d["pairs"] == 1444
            and d["events"] == 152
            and not d["fallback"],
            "different pilot outcome",
        )


def completion(rows):
    counts = Counter(r["status"] for r in rows)
    return counts["ok"], len(rows), counts["memory_limit"], counts["timeout"]


def classes(data):
    for sweep in ("row", "column"):
        for plan in experiment.ARMS:
            rows = [r for r in data["rows"] if r["sweep"] == sweep and r["plan"] == plan]
            shared = {
                r["name"]: r["dispatch_path"][0]
                for r in rows
                if r["factor_path"] and r["mode"] == "ids" and not r["call"]
            }
            baseline = {
                r["name"]: r["dispatch_path"][0]
                for r in data["rows"]
                if r["sweep"] == sweep
                and r["plan"] == "contact-compact"
                and r["mode"] == "ids"
                and r["factor_path"]
                and not r["call"]
            }
            ratios = [
                baseline[k]["peak_bytes"] / shared[k]["peak_bytes"]
                for k in shared.keys() & baseline.keys()
            ]
            yield (
                sweep,
                plan,
                *completion(rows),
                len(ratios),
                f"{median(ratios):.4f}",
                sum(r < 1 for r in ratios),
                f"{min(ratios):.4f}",
                *(
                    sum(d.get(k, 0) for d in shared.values())
                    for k in ("reclaim_marked", "reclaim_records", "saturation_columns")
                ),
            )


def profile(data, arms=experiment.ARMS):
    cap = data["meta"]["memory_mb"]
    groups = defaultdict(list)
    finished = Counter()
    for r in data["rows"]:
        groups[r["mode"], r["plan"], r["sweep"]].append(r)
        if r["status"] == "ok":
            finished[r["mode"], r["sweep"], r["name"], r["call"]] += 1
    # The class capture retains request clocks and operator charges.
    # Only the separate degree study samples per-worker resident peaks.
    if "usage" in data:
        samples = [(e["control"], e["rss_bytes"]) for e in data["usage"]]
    else:
        samples = [(key, "—") for key in sorted(groups)]
    for (mode, plan, sweep), resident in samples:
        rows = groups[mode, plan, sweep]
        clocks = [
            r[mode + "_ns"]
            for r in rows
            if finished[mode, sweep, r["name"], r["call"]] == len(arms)
        ]
        ok = sum(r["status"] == "ok" for r in rows)
        wall = sum(r["wall_ns"] for r in rows)
        yield (
            cap,
            mode,
            sweep,
            plan,
            *completion(rows),
            resident,
            max((d["peak_bytes"] for r in rows for d in r["dispatch_path"]), default=0),
            len(clocks),
            f"{ok * 1e9 / wall:.3f}",
            *(f"{quantile(clocks, q):.3f}" if clocks else "—" for q in (50, 95, 99)),
        )


def product(data):
    cap = data["meta"]["memory_mb"]
    groups = defaultdict(list)
    for r in data["rows"]:
        groups[r["name"], r["sweep"], r["plan"]].append(r)
    for (name, sweep, plan), rows in sorted(groups.items()):
        first = next(r for r in rows if r["mode"] == "ids" and not r["call"])
        d = next(iter(first["dispatch_path"]), {})
        yield (
            cap,
            name,
            sweep,
            plan,
            *completion(rows),
            first["status"],
            *(
                d.get(k, "—")
                for k in (
                    "peak_bytes",
                    "events",
                    "pairs",
                    "reclaim_marked",
                    "reclaim_pending",
                    "reclaim_records",
                    "reclaim_slots",
                    "saturation_columns",
                    "saturation_hits",
                    "saturation_misses",
                )
            ),
        )


def shapes(data):
    groups = defaultdict(dict)
    for config, records in data["runs"].items():
        for item in records:
            d = item["receipt"]
            if item["limit"] is None and item["family"] != "opening":
                groups[config, item["family"], item["n"], item["depth"], item["column"]][
                    d["contact_policy"]
                ] = d
    for (config, family, n, d, column), prices in sorted(groups.items()):
        saturated = prices["saturate"]
        yield (
            config,
            family,
            n,
            d,
            "column" if column else "row",
            saturated["events"],
            prices["compact"]["pairs"],
            saturated["pairs"],
            *(prices[key.removeprefix("contact-")]["peak_bytes"] for key in experiment.ARMS),
            saturated["reclaim_marked"],
            saturated["reclaim_records"],
            saturated["saturation_columns"],
        )


def render(root):
    generated = load(root, "units.json.gz")
    audits = units.verify(generated)
    proofs = weighted.verify(load(root, "weighted.json.gz"))
    pilot(load(root, "opening-pilot.json"))
    class_data = load(root, "classes.json.gz")
    labels = study.verify(class_data, experiment.PANEL)
    experiment.contract(class_data, read(experiment.ORIGINAL / "ledger.json.gz"), {})
    degree = {}
    paid = {}
    for cap in experiment.CAPS:
        data = load(root, f"degree-{cap}.json.gz")
        experiment.verify(data, cap, paid)
        for key in ("compiler", "binaries", "db", "source", "tree"):
            require(data["meta"][key] == class_data["meta"][key], "changed executable or store")
        degree[cap] = data
    print("# Live discovery storage under fixed event schedules\n")
    print(f"Native source `{experiment.SOURCE}`. Every archive passed its independent checks.")
    print("Diagnostic timings include verification overhead. CPU and caches were shared.\n")
    table(["Archive", "SHA-256"], DIGESTS.items())
    print("\n## Exact synthetic controls\n")
    print(
        f"Recorded {audits['complete']} complete traces and {audits['refused']} interrupted prefixes."
    )
    print("Both digests match the independent formulas or small-graph replay, including")
    print("all refused prefixes at their recorded cut. The earlier pilot erroneously expected")
    print("a declined index at 18,568 bytes. Both pilot answers were correct and the")
    print("index was accepted. Both receipts precede the final implementation.\n")
    print("Peak columns are path charges in bytes. C and S are Compact and Saturate.")
    print("Marked counts retired arrival records. Read counts records scanned by compaction.")
    print("Early counts columns unlinked before exhaustion. These last three use Saturate.\n")
    table(
        "Directory Case n d Sweep Events C-calls S-calls Compact Reclaim Stream Trim Saturate Marked Read Early".split(),
        shapes(generated),
    )
    print("\n### Weighted producer and exact cut\n")
    print("Each plan was replayed against the independently checked Compact factors,")
    print("explicit decisions, paid event tapes and weighted scalars from five fixtures.")
    print("OPT is the sum of per-query private meeting optima. All event sums are equal.\n")
    table(
        "Plan Cases Events OPT Early".split(),
        [(k, x["cases"], x["events"], x["optimum"], x["saturated"]) for k, x in proofs.items()],
    )
    print("\n## Compact YAGO with 299,694 triples\n")
    print(
        f"The 92-label diagnostic retained {labels.get('ok', 0):,} typed counts among {sum(labels.values()):,} requests."
    )
    print("Matched active labels use the first embedded attempt in each sweep.")
    print("Ratios divide Compact's path reservation by the candidate's reservation.")
    print("Losses have a ratio below one. Coverage and release counts sum over active labels.\n")
    table(
        "Sweep Plan OK Attempts Memory Timeouts Matched Median Losses Worst Marked Read Early".split(),
        classes(class_data),
    )
    print("\n### Eight degree products, both surfaces\n")
    print("RSS is the worker child high-water mark in bytes for all 16 requests")
    print("of one plan, sweep, mode and limit, including database loading and")
    print("any replacement worker. Charge is the largest logged path reservation.")
    print("Rates divide typed counts by wall seconds across all attempts. Times")
    print("in ms use only attempts that succeeded on all five plans within the same")
    print("limit and sweep, including first calls. This short panel includes startup effects.\n")
    table(
        "MiB Mode Sweep Plan OK Attempts Memory Timeouts RSS Charge Matched Rate p50 p95 p99".split(),
        (line for data in degree.values() for line in profile(data)),
    )
    print("\n### Outcome and work by product\n")
    print("The four attempts for a product here include two embedded requests")
    print("and two HTTP requests. All work counters describe the first embedded")
    print("attempt, including partial work when it failed. Pending records await")
    print("the next compaction. Slots are cleared during reindexing. Hits and")
    print("misses are membership checks for the remaining suffix.\n")
    table(
        (
            "MiB Label Sweep Plan OK Attempts Memory Timeouts First Charge Events Calls Marked "
            "Pending Read Slots Early Hits Misses"
        ).split(),
        (line for data in degree.values() for line in product(data)),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    render(parser.parse_args().root)
