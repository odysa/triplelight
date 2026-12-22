"""Archive report for the checked-mass ledger and its 16-bit control."""

import argparse
from collections import defaultdict
from pathlib import Path

from contact_demo import checksum, require
from contact_memory_report import completion, profile
from contact_rent_yago import read
from contact_report import table
from contact_thread_report import repeat_table
import contact_wide as study
import contact_wide_units as units
import contact_wide_weighted as weighted

DIGESTS = {
    "units": "768c76c2dc870d7b9a9a985a832511b66a83c8bd539008e3795ab6bbebe59a32",
    "weighted": "4f1597ad3a357511cda43c62a655e833e9a0204d902abb69f6e484634c1f6a93",
    "classes": "369cdc78ec4feaf839aefa87d79d8d4a6d031c83d1b2fe3fd60103a32da70870",
    "degree-64": "1bee1c3a5dc0387a45ac11e6c84e5950d0f9e1175aebbe67609a83529ef6fbc5",
    "degree-128": "674e1bf7b29a1244eebca159670192aa126316e76fefb88ac8d3b1a1f5d9cfa8",
}


def load(root, key):
    p = root / (key + ".json.gz")
    require(checksum(p.read_bytes()) == DIGESTS[key], "invalid evidence digest")
    return read(p)


def controls(data):
    for layout, runs in data["runs"].items():
        for row in runs["first"]:
            yield layout, row
    for row in data["boundary"]:
        yield "matrix", row


def boundary(data):
    for layout, row in controls(data):
        d = row["receipt"]
        n = row["n"]
        mode = d["contact_policy"]
        active = d["thread_active"]
        width = d.get("thread_bits", 16 if active else 0)
        yield (
            layout,
            row["family"],
            n,
            row["cap"] or "full",
            mode,
            width,
            "declined" if d["fallback"] else "ok",
            "–" if d["fallback"] else row["count"],
            d["pairs"],
            d["events"],
            4 * n + 4,
            d["peak_bytes"],
            d["park_bytes"],
            d["park_count"],
            d["park_resumed"],
            d["park_skipped"],
        )


def matched(data):
    plans = defaultdict(dict)
    for r in data["rows"]:
        if r["mode"] == "ids" and r["call"] == 0 and r["status"] == "ok" and r["factor_path"]:
            plans[r["name"], r["sweep"]][r["plan"]] = r["dispatch_path"][0]
    for (name, s), d in sorted(plans.items()):
        if set(d) == set(study.ARMS):
            yield name, s, *(d[p] for p in study.ARMS)


def widths(scope, data):
    rows = defaultdict(list)
    for _, s, a, b in matched(data):
        rows[s, b["thread_bits"]].append((a, b))
    for (s, w), records in sorted(rows.items()):
        yield (
            scope,
            s,
            w,
            len(records),
            sum(b["park_count"] for _, b in records),
            sum(a["peak_bytes"] > b["peak_bytes"] for a, b in records),
            sum(a["peak_bytes"] - b["peak_bytes"] for a, b in records),
        )


def probes(data):
    for label, s, a, b in matched(data):
        yield (
            label,
            s,
            b["thread_bits"],
            b["saturation_opened"],
            min(b["sources"], b["targets"]),
            b["events"],
            b["pairs"],
            b["park_count"],
            a["park_bytes"],
            b["park_bytes"],
            a["peak_bytes"],
            b["peak_bytes"],
        )


def render(root):
    data = load(root, "units")
    totals = units.verify(data)
    queries = weighted.verify(load(root, "weighted"))
    panels = {}
    for scope, cap in (("classes", None), (64, 64), (128, 128)):
        panel = load(root, "classes" if cap is None else "degree-" + str(cap))
        study.verify(panel, cap)
        panels[scope] = panel
        for key in ("source", "tree", "compiler", "db", "binaries"):
            require(panel["meta"][key] == panels["classes"]["meta"][key], "different native input")
    print("# Extending suspended deadlines through checked bag bounds\n")
    print(f"Measured source `{study.SOURCE}`.\n")
    table(["File", "SHA-256"], [(k + ".json.gz", v) for k, v in DIGESTS.items()])
    print("\n## Native replay\n")
    print("The ordinary controls reproduce every earlier trace. The first breakpoint is")
    print("recorded independently in each directory. Complete and refused below refer")
    print("only to the separate high-weight matrix. Interrupted counts stay excluded.\n")
    table(["Scope", "Records"], list(totals.items()))
    print()
    table(["Policy", "Weighted", "Shared"], [(p, *x) for p, x in queries.items()])
    print("\nThe matrix uses the ordinary hash directory. Each endpoint counts once except")
    print("for the final column. Its weight makes the full bag as large as u64 allows")
    print("at this width. Bits is zero on the explicit queue. Peak and Heap are charged")
    print("bytes. OPT measures all cells. A refusal retains the stopped prefix only.\n")
    table(
        "Directory Input n Limit Policy Bits Status Count Visits Events OPT Peak Heap Due Resumed Skipped".split(),
        boundary(data),
    )
    print("\n## Compact YAGO\n")
    print("Every request contributes to attempts, including memory and timeout failures.\n")
    table(
        "Panel Plan OK Attempts Memory Timeouts".split(),
        [
            (scope, p, *completion([r for r in d["rows"] if r["plan"] == p]))
            for scope, d in panels.items()
            for p in study.ARMS
        ],
    )
    print("\nThe next table uses only the first successful matched embedded call at index zero.")
    print("Lower counts labels with reduced charge. Delta sums per-query peak differences")
    print("in bytes. It is not a simultaneous resident measurement.\n")
    table(
        "Panel Sweep Bits Labels Jobs Lower Delta".split(),
        (r for scope, d in panels.items() for r in widths(scope, d)),
    )
    print("\nAll matched 128 MiB degree controls follow. Heap and peak are bytes, ordered")
    print("by 16-bit control then wider candidate. Both preserve the same ordered decisions.\n")
    table(
        "Label Sweep Bits Opened Columns Events Visits Jobs Thread-Heap Wide-Heap Thread-Peak Wide-Peak".split(),
        probes(panels[128]),
    )
    print("\nRSS and charged bytes are distinct maxima. Rate counts verified requests")
    print("per elapsed second. Latency uses nearest-rank milliseconds for matched")
    print("successes with shared filesystem caches. This host was available to other processes.\n")
    print(
        "Class workers have no separate RSS sample. Degree labels identify the memory limit in MiB.\n"
    )
    table(
        "Panel MiB Mode Sweep Plan OK Attempts Memory Timeouts RSS Charge Matched Rate p50 p95 p99".split(),
        ((scope, *r) for scope, records in panels.items() for r in profile(records, study.ARMS)),
    )

    repeat_table(panels, study.ARMS)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    render(p.parse_args().root)
