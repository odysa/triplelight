"""Reconstruct the fixed witness and ranked certificate comparison."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from contact_activation_report import comparisons, latencies
from contact_demo import checksum, require, shape_bounds
from contact_rank import ARMS, CASES, SOURCE, verify
from contact_report import table
from contact_retire_report import by_sweep

RECEIPT = "a38c9139ca6fa419e8c8b5844543339bbb2d44f875601e1950afcf6cad7d1f10"


def groups(rows):
    for name in CASES:
        sample = [r for r in rows if r["name"] == name and r["status"] == "ok"]
        yield name, sample, [[r for r in sample if r["arm"] == arm] for arm in ARMS]


def outcomes(rows):
    for name, sample, arms in groups(rows):
        yield (name, shape_bounds(name), by_sweep(sample, "events"), by_sweep(sample, "edges"),
               *(len(arm) for arm in arms))


def by_plan(rows, key):
    for name, _, arms in groups(rows):
        yield (name, *(by_sweep(arm, key, largest=key == "peak_bytes") for arm in arms))


def ranks(rows):
    fields = ("contact_promotions", "rank_assignments", "rank_cached_new", "rank_conflicts",
              "rank_order", "rank_jumps", "rank_alternations", "rank_full", "rank_locks",
              "rank_dense_jumps", "rank_layers", "rank_bytes")
    for name, _, arms in groups(rows):
        for plan, arm in zip(ARMS, arms):
            if plan not in ("contact-pivot", "contact-double"):
                yield name, plan.removeprefix("contact-"), *(by_sweep(arm, k) for k in fields)


def report(path):
    raw = path.read_bytes()
    data = json.loads(gzip.decompress(raw))
    result = verify(data)
    require(checksum(raw) == RECEIPT, "published receipt changed")
    rows = data["rows"]
    print("# Multiple witnesses on implicit positive products\n")
    print(f"Worker `{SOURCE}`. Receipt SHA-256 `{RECEIPT}`.\n")
    print(f"The panel includes all {len(rows)} requests. Each completion matched the typed reference.")
    print("All completed plans for a fixed sweep agreed on traversal work and paid visits.\n")
    counts = {k: Counter(v) for k, v in result["statuses"].items()}
    table(["Plan", "Correct", "Timeout", "Memory limit"],
          [(k, c["ok"], c["timeout"], c["memory_limit"]) for k, c in counts.items()])
    names = [key.removeprefix("contact-") for key in ARMS]
    print("\n## Matched outcomes\n")
    table([*names, "Blocks"], [(*k.split("/"), v) for k, v in sorted(result["matched"].items())])
    print("\n## Local diagnostics\n")
    print("The rate is correct completions per summed supervisor request wall second, including")
    print("failures. Common counts requests completed by every arm. Nearest-rank percentiles in")
    print("milliseconds use only common completions. The last two columns use the scheduler clock.")
    print("Calls 1 and 2 share a fresh worker. The operating system cache was uncontrolled.\n")
    table(["Mode", "Call", "Plan", "Total", "Correct", "Failed", "Rate", "Common",
           "p50", "p95", "p99", "Sched p50", "Sched p95"], latencies(rows, ARMS))
    print("\n## Bits against individual controls\n")
    print("Rescued and lost are exclusive completions. Paired compares all common completions")
    print("for that pair of plans across both calls. Slower counts elapsed-time increases.")
    print("Ratios divide bits time by control time. A value above one is a regression.\n")
    table(["Mode", "Control", "Rescued", "Lost", "Paired", "Slower", "Median", "Worst"],
          comparisons(rows, ARMS, "contact-bits"))
    print("\n## Counts and common work\n")
    print("Each plan has eight attempts per family and size. OPT is the exact retained meeting")
    print("prefix cost. Dashes denote missing completions. A slash separates row and column sweeps.\n")
    table(["Case", "OPT", "Events", "Edges", *names], outcomes(rows))
    for section, key in (("Explicit decisions", "pairs"),
                         ("Decisions buying events", "contact_paid"),
                         ("Inspected roster positions", "contact_ordinal_checks"),
                         ("Maximum operator reservation in bytes", "peak_bytes")):
        print(f"\n## {section}\n")
        table(["Case", *names], by_plan(rows, key))
    print("\n## Rank work\n")
    print("New counts unpaid nominations. Conflicts indicate a different witness than the owner.")
    print("Order counts known owners outside a prefix. Jumps skip a covered rank interval and")
    print("alternations land at a higher rank that a local link skips. Full denotes rows with")
    print("universal coverage. Locks and gaps measure dense complement use. Bytes is the added")
    print("reverse directory and complement charge, already included in the operator peak.\n")
    table(["Case", "Plan", "Ranks", "Owners", "New", "Conflicts", "Order", "Jumps", "Alternations",
           "Full", "Locks", "Gaps", "Layers", "Bytes"], ranks(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    report(parser.parse_args().ledger)
