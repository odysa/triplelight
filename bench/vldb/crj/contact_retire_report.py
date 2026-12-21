"""Render the published retirement controls from typed and failure receipts."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

import contact_demo as demo
from contact_demo import require
from contact_report import table
from contact_retire import ARMS, verify

RECEIPT = "a8893e19329b8155416a3cf78bb06a8120d8ffdbcb4911ce55b2fd584df1c575"


def by_sweep(rows, key, largest=False):
    result = []
    for sweep in ("row", "column"):
        values = {r["dispatch"][0][key] for r in rows if r["sweep"] == sweep and r["status"] == "ok"}
        require(len(values) <= 1 or largest, "surface or repetition changed " + key)
        result.append(max(values) if values else "—")
    return result[0] if result[0] == result[1] else f"{result[0]} / {result[1]}"


def outcomes(rows):
    for arm in ARMS:
        for mode in demo.FILES:
            selected = [r for r in rows if (r["arm"], r["mode"]) == (arm, mode)]
            statuses = Counter(r["status"] for r in selected)
            require(set(statuses) <= {"ok", "timeout"}, "unreported status")
            yield arm, mode, len(selected), statuses["ok"], statuses["timeout"]


def controls(rows):
    for name in demo.ALL:
        frames = {r["frame"] for r in rows if r["name"] == name}
        for frame in sorted(frames):
            sample = [r for r in rows if r["name"] == name and r["frame"] == frame]
            before, after = ([r for r in sample if r["arm"] == arm] for arm in ARMS)
            yield (name, frame, *(sum(r["status"] == "ok" for r in arm) for arm in (before, after)),
                   demo.shape_bounds(name), by_sweep(sample, "events"), by_sweep(before, "pairs"),
                   by_sweep(after, "pairs"), by_sweep(after, "contact_negative_pairs"),
                   by_sweep(before, "peak_bytes", True), by_sweep(after, "peak_bytes", True))


def payments(rows):
    fields = ("contact_closed_rows", "contact_closed_columns", "contact_forward_pairs",
              "contact_future_pairs", "contact_replaced_pairs")
    for name in demo.ALL:
        sample = [r for r in rows if r["name"] == name and r["arm"] == "contact-retire"
                  and r["frame"] == "control" and r["status"] == "ok"]
        if any(r["dispatch"][0]["contact_closed_columns"] or r["dispatch"][0]["contact_closed_rows"]
               for r in sample):
            yield name, demo.expected(name), *(by_sweep(sample, k) for k in fields)


def report(path):
    receipt = path.read_bytes()
    data = json.loads(gzip.decompress(receipt))
    result = verify(data)
    require(demo.checksum(receipt) == RECEIPT, "published archive changed")
    rows = data["rows"]
    print("# Retirement of exhausted endpoint roles\n")
    print(f"Receipt SHA-256 `{RECEIPT}`.\n")
    print(f"The same worker ran both plans across {result['attempts']} attempts. All completed requests")
    print("matched the expected typed count. Timeouts remain in every denominator.\n")
    table(["Plan", "Surface", "Attempts", "Correct", "Timeout"], outcomes(rows))
    pairs = Counter(result["matched"])
    print(f"\nBoth plans completed in {pairs['ok/ok']} pairs with identical event, edge and seek counts.")
    print(f"Groups alone completed in {pairs['ok/timeout']}, retirement alone in {pairs['timeout/ok']},")
    print(f"and neither completed in {pairs['timeout/timeout']}.\n")
    print("## Paired work by case\n")
    print("G and R denote the immutable grouped plan and retirement. Correct counts have denominator")
    print("eight per plan. A slash separates row and column results when they differ. Dashes indicate")
    print("missing observations. OPT is the offline meeting-prefix cost. Explicit cells, explicit")
    print("negative decisions and maximum operator charge in bytes describe completed requests only.\n")
    table(["Case", "Reader", "G correct", "R correct", "OPT", "Events", "G explicit", "R explicit",
           "R negative", "G peak", "R peak"], controls(rows))
    print("\n## Nonempty retirement records\n")
    print("The control reader reports physical rows and columns closed. Forward counts demanded")
    print("arrivals used to replace earlier row subtotals. Future counts deferred positives from")
    print("retired columns. Replaced counts the subset superseded by a full row. The last three")
    print("columns are distinct pair incidences before multiplying by endpoint weights.\n")
    table(["Case", "COUNT", "Rows", "Columns", "Forward", "Future", "Replaced"], payments(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    report(parser.parse_args().ledger)
