"""Generate and verify all published direct, label-only and mixed coverage comparisons."""

import argparse
from pathlib import Path
from statistics import median

from contact_demo import checksum, require
from contact_memory_report import completion, profile
import contact_mixed as study
import contact_mixed_model as model
import contact_mixed_units as units
import contact_mixed_weighted as weighted
from contact_rent_yago import read
from contact_report import table

DIGESTS = {
    "units": "9653ce23c51ff4629484e886de7cc4834f79f973ca1a97f810105afa9635db05",
    "weighted": "ef3806175e4816fbf2e53e43cfc1c184204a4d41d1d1a9d0232d2b6c57637e45",
    "classes": "d5628346e574aed0cfe6f8f2d5f10415f1547030971f92817eb4ee2740db23b7",
    "degree-128": "00ed07024cd8d0c2e2498f3d6bd4ffbb3e191380fe9e56a343992cf23066fa0d",
    "degree-64": "5dc1189d3e900204f8d48958c118b29b7dd4f81834bd777c7daffb3e8f95c020",
}


def load(root, name):
    p = root / (name + ".json.gz")
    require(checksum(p.read_bytes()) == DIGESTS[name], "different archive")
    return read(p)


def shapes(data):
    for layout, records in data["runs"].items():
        for row in records:
            d = row["receipt"]
            name, n, column, cap = (row[k] for k in ("family", "n", "column", "limit"))
            plan = d["contact_policy"]
            if cap is not None or (layout != "control" and n != 127):
                continue
            _, stats = model.replay(name, n, column, plan)
            yield (
                layout,
                name,
                n,
                "column" if column else "row",
                plan,
                model.optimum(name, n),
                d["events"],
                d["pairs"],
                d["peak_bytes"],
                stats["peak_reverse"],
                d.get("saturation_hits", 0),
                d.get("saturation_labels", 0),
                d.get("saturation_misses", 0),
                d.get("saturation_prepaid", 0),
            )


def budgets(data):
    for layout, records in data["runs"].items():
        for row in records:
            if row["limit"] is None:
                continue
            d = row["receipt"]
            yield (
                layout,
                row["family"],
                row["limit"],
                d["contact_policy"],
                "refused" if d["fallback"] else "complete",
                d["peak_bytes"],
                d["events"],
                d["pairs"],
            )


def matched(data):
    ledger = {}
    for row in data["rows"]:
        if (
            row["mode"] == "ids"
            and row["call"] == 0
            and row["status"] == "ok"
            and row["factor_path"]
        ):
            key = (row["name"], row["sweep"])
            ledger.setdefault(key, {})[row["plan"].removeprefix("contact-")] = row["dispatch_path"][
                0
            ]
    for (label, sweep), plans in sorted(ledger.items()):
        if set(plans) != set(model.PLANS):
            continue
        mixed = plans["mixed"]["pairs"]
        require(
            all(mixed <= p["pairs"] for p in plans.values()),
            "more explicit work with combined proof",
        )
        yield label, sweep, plans


def classes(data):
    for sweep in ("row", "column"):
        groups = [plans for _, s, plans in matched(data) if s == sweep]
        for plan in model.PLANS:
            charges = [p["trim"]["peak_bytes"] / p[plan]["peak_bytes"] for p in groups]
            changed = [p["trim"]["pairs"] - p[plan]["pairs"] for p in groups]
            yield (
                sweep,
                plan,
                len(charges),
                sum(x > 0 for x in changed),
                sum(changed),
                f"{median(charges):.4f}",
                sum(x < 1 for x in charges),
                f"{min(charges):.4f}",
                *(
                    sum(p[plan].get("saturation_" + k, 0) for p in groups)
                    for k in ("columns", "hits", "labels", "misses")
                ),
            )


def work(data):
    for name, sweep, plans in matched(data):
        mixed = plans["mixed"]
        yield (
            name,
            sweep,
            mixed["events"],
            *(plans[k]["pairs"] for k in model.PLANS),
            plans["trim"]["peak_bytes"],
            mixed["peak_bytes"],
            mixed["saturation_columns"],
            mixed["saturation_hits"],
            mixed["saturation_labels"],
            mixed["saturation_misses"],
        )


def render(root):
    synthetic = load(root, "units")
    tests = units.verify(synthetic)
    producers = weighted.verify(load(root, "weighted"))
    labels = load(root, "classes")
    study.verify(labels, None)
    degrees = {}
    for cap in (128, 64):
        data = load(root, f"degree-{cap}")
        study.verify(data, cap)
        for key in ("source", "tree", "compiler", "binaries", "db"):
            require(labels["meta"][key] == data["meta"][key], "different worker")
        degrees[cap] = data
    print("# Retiring a live column with a mixture of proofs\n")
    print(f"One native revision `{study.SOURCE}`. All clocks include diagnostic overhead.\n")
    table(["Archive", "SHA-256"], [(name + ".json.gz", h) for name, h in DIGESTS.items()])
    print("\n## Synthetic coverage and exact costs\n")
    print(
        f"All {tests['complete']} full tapes and {tests['refused']} interrupted prefixes passed independent replay."
    )
    print("OPT counts private meeting events. Charge is the peak path reservation in bytes.")
    print("Live is the modelled high-water mark of reverse discoveries that still have")
    print("a consumer. Physical capacity can exceed this number. Direct and Group count")
    print("successful suffix tests. Miss means an unresolved position and Future counts")
    print("global credits before any whole-row corrections. Column means transposed.\n")
    table(
        "Directory Shape n Sweep Plan OPT Events Visits Charge Live Direct Group Miss Future".split(),
        shapes(synthetic),
    )
    print("\n### Both sides of the observed peak\n")
    print("The two caps are the unbounded Mixed peak and one byte below that observation.")
    print("Visits count complete decisions only. Partial payment data stays in the archive.\n")
    table("Directory Shape Cap Plan Status Charge Events Visits".split(), budgets(synthetic))
    print("\n### Weighted queries\n")
    print("Every plan has the same 204-event sum of private meeting optima. Omitted")
    print("counts positive explicit decisions removed from Trim. Early counts early closures.")
    print("Future counts new addressed or grouped credits before row replacement.\n")
    columns = ["cases", "events", "omitted", "early", "future"]
    table(["Plan", *columns], [(name, *(r[k] for k in columns)) for name, r in producers.items()])
    print("\n## Compact YAGO with 299,694 triples\n")
    print("Each attempt is one invocation over embedded Rust or HTTP. Class failures")
    print("are retained including the nullable fallback. A success requires the typed count.\n")
    table(
        "Scope Plan OK Invocations Memory Timeouts".split(),
        [
            (name, p, *completion([r for r in data["rows"] if r["plan"] == p]))
            for name, data in [("classes", labels), *degrees.items()]
            for p in study.ARMS
        ],
    )
    print("\n### Matched active classes\n")
    print("Use the first embedded attempt only. Changed counts labels with fewer")
    print("visits than Trim. Saved totals those visits. Byte ratios divide Trim")
    print("by the candidate. Losses are ratios below one.\n")
    table(
        "Sweep Plan Matched Changed Saved Median Losses Worst Early Direct Group Miss".split(),
        classes(labels),
    )
    print("\n### Degree products, 128 MiB\n")
    print("Each plan column gives the number of explicit visits. Two charge columns")
    print("are peak bytes. Early, Direct, Group and Miss describe Mixed only.\n")
    table(
        [
            "Label",
            "Sweep",
            "Events",
            *model.PLANS,
            "Trim-B",
            "Mixed-B",
            "Early",
            "Direct",
            "Group",
            "Miss",
        ],
        work(degrees[128]),
    )
    print("\n### Resource measurements for the degree panel\n")
    print("RSS is the per-worker child maximum in bytes. Charge is the highest")
    print("admitted path reservation, including interrupted attempts. Rate is")
    print("verified requests per wall second over all attempts. The three")
    print("quantiles in milliseconds compare only attempts successful in every")
    print("arm within the same sweep, surface and budget. They include first requests")
    print("and share the filesystem cache. See the protocol for limitations.\n")
    table(
        "MiB Mode Sweep Plan OK Attempts Memory Timeouts RSS Charge Matched Rate p50 p95 p99".split(),
        (record for data in degrees.values() for record in profile(data, study.ARMS)),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    render(parser.parse_args().root)
