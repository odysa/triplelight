"""Render the paired local suppression trials without dropping failed calls."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from contact_activation_report import comparisons, latencies
from contact_demo import checksum, require, shape_bounds
from contact_mask import ARMS, CASES, SOURCE, verify
from contact_report import table
from contact_retire_report import by_sweep

RECEIPT = "e1c0ff6184e2c9b67bb2193c01c23d877ea9e4c9724ef0bf870c82449744ffbb"


def groups(rows):
    for name in CASES:
        completed = [r for r in rows if r["name"] == name and r["status"] == "ok"]
        yield name, completed, [[r for r in completed if r["arm"] == arm] for arm in ARMS]


def outcomes(rows):
    for name, completed, controls in groups(rows):
        yield (name, shape_bounds(name), by_sweep(completed,"events"), by_sweep(completed,"edges"),
               by_sweep(completed,"pairs"), *(len(arm) for arm in controls))


def by_plan(rows, field):
    for name, _, controls in groups(rows):
        yield (name, *(by_sweep(arm, field, field == "peak_bytes") for arm in controls))


def memo(rows):
    fields = ("queries","nodes","probes","local","reuses","fills","bits","cleared",
              "live","high","records","bytes","compactions")
    for name, _, controls in groups(rows):
        for plan, arm in zip(ARMS[1:], controls[1:]):
            observed = [r for r in arm if "mask_queries" in r["dispatch"][0]]
            if observed:
                yield name, plan.removeprefix("contact-"), *(by_sweep(observed, "mask_" + k) for k in fields)


def report(path):
    raw = path.read_bytes()
    data = json.loads(gzip.decompress(raw))
    result = verify(data)
    require(checksum(raw) == RECEIPT, "published receipt changed")
    rows = data["rows"]
    print("# Local first-label proofs and compressed rank masks\n")
    print(f"Worker `{SOURCE}`. Ledger SHA-256 `{RECEIPT}`.\n")
    print(f"{len(rows)} requests, two query surfaces and two sweeps on each synthetic base.")
    print("Successful plans in a given sweep agreed on typed counts, decision order, events,")
    print("edges and paid visits. The raw ledger retains all failures.\n")
    counts = {k: Counter(v) for k, v in result["statuses"].items()}
    table(["Plan","Correct","Timeout","Memory limit"],
          [(k,c["ok"],c["timeout"],c["memory_limit"]) for k,c in counts.items()])
    names = [k.removeprefix("contact-") for k in ARMS]
    print("\n## Matched outcomes\n")
    table([*names, "Requests"], [(*k.split("/"),v) for k,v in sorted(result["matched"].items())])
    print("\n## Request and scheduler observations\n")
    print("Rate divides correct completions by the sum of all request wall seconds, including")
    print("failures. Common counts calls completed by every plan. Nearest-rank percentiles in")
    print("milliseconds use this matched subset. Calls 1 and 2 share a worker. Other jobs ran")
    print("on the host and the operating system cache was uncontrolled.\n")
    table(["Mode","Call","Plan","Total","Correct","Failed","Rate","Common",
           "p50","p95","p99","Sched p50","Sched p95"], latencies(rows, ARMS))
    print("\n## Switch against individual controls\n")
    print("Rescued and lost are exclusive completions. Paired compares all common completions")
    print("for that pair of plans across both calls. Slower counts elapsed-time increases.")
    print("Ratios divide switch time by control time. A value above one is a regression.\n")
    table(["Mode", "Control", "Rescued", "Lost", "Paired", "Slower", "Median", "Worst"],
          comparisons(rows, ARMS, "contact-switch"))
    print("\n## Purchased work and completed attempts\n")
    print("OPT prices retained meeting prefixes. Each plan had eight attempts per case.")
    print("A slash separates row and column sweeps. Dashes indicate missing completions.\n")
    table(["Case","OPT","Events","Edges","Explicit",*names], outcomes(rows))
    for section, field in (("Inspected roster positions", "contact_ordinal_checks"),
                           ("Rank jumps landing on other skipped ordinals", "rank_alternations"),
                           ("Maximum operator charge in bytes", "peak_bytes")):
        print(f"\n## {section}\n")
        table(["Case", *names], by_plan(rows, field))
    print("\n## Active suppression tables\n")
    print("Nodes counts all visited tree nodes. Leaf probes include the local hits. Reuses")
    print("count subtrees pruned with memoized bits. Fills update an internal node. High is")
    print("the maximum live key count after each update. Records include empty masks pending")
    print("compaction. Bytes covers the final resident memo buffers. An inactive switch")
    print("has no memo counters. Compare with the completed attempts to identify inactivity.\n")
    table(["Case","Plan","Queries","Nodes","Probes","Local","Reuses","Fills","Bits","Lifted",
           "Live","High","Records","Bytes","Rebuilds"], memo(rows))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    report(parser.parse_args().ledger)
