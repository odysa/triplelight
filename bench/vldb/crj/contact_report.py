"""Render the published contact diagnostic, with no solver or disk base required."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from contact_demo import BASE, CASES, CONTACT, LAYOUTS, checksum, expected, require, shape_bounds, validate

RECEIPT = "e56d96a02be53bded794cb941354286e8d89f0ce7e80c75f8c7c307f9efc3724"
SOURCE = "1d9bef9b39bba6e0b33e040b4c4f2b7d94e40cd7"
TREE = "42e451336debf24b220a5a7c0ab535c229067082"


def published(data):
    result = validate(data)
    require((data["meta"]["source"], data["meta"]["tree"]) == (SOURCE, TREE), "wrong worker source")
    require(result == {"attempts": 760, "statuses": {"ok": 760}, "comparisons": 168},
            "published run changed")
    return result


def table(header, lines):
    def row(items):
        print("|", " | ".join(map(str, items)), "|")

    row(header)
    row(["---"] * len(header))
    for items in lines:
        row(items)


def diagnostics(rows):
    totals = Counter()
    for r in rows:
        log = r["dispatch"][0]
        totals[r["arm"], log.get("contact")] += 1
    for arm in (*BASE, *CONTACT):
        yield arm, totals[arm, None], totals[arm, "certified"], totals[arm, "meeting"]


def alternatives(rows):
    events = {(r["name"], r["arm"], r["sweep"]): r["dispatch"][0]["events"] for r in rows}

    def both(name, arm):
        a, b = [events.get((name, arm, sweep), "—") for sweep in ("row", "column")]
        return a if a == b else f"{a} / {b}"

    for name in CASES:
        yield name, shape_bounds(name), *(both(name, arm) for arm in (*BASE, *CONTACT))


def groups(rows):
    for name, (_, m, n) in CASES.items():
        logs = [r["dispatch"][0] for r in rows if r["name"] == name and r["arm"] == "contact-groups"]
        work = {(r["pairs"], r["edges"], r["events"], r["contact_reserved"], r["contact_redeemed"])
                for r in logs}
        require(len(work) == 1, "grouped work differs across orientations")
        pairs, edges, events, reserved, redeemed = work.pop()
        ratio = events / shape_bounds(name)
        yield (name, m * n, expected(name), pairs, edges, events, f"{ratio:.6f}",
               reserved, redeemed, max(log["peak_bytes"] for log in logs))


def physical(data):
    sizes = {s["layout"]: s["bytes"] for s in data["stores"] if s["name"] == "billion-cell"}
    fields = ("seeks", "frame_advances", "lane_advances", "project_plain", "project_gap",
              "project_shared", "project_fallback", "peak_bytes")
    for layout in LAYOUTS:
        for frame in ("control", "carry", "project-carry"):
            logs = [r["dispatch"][0] for r in data["rows"] if r["name"] == "billion-cell"
                    and r["layout"] == layout and r["frame"] == frame]
            observations = {tuple(log.get(field, 0) for field in fields) for log in logs}
            require(len(logs) == 8 and len(observations) == 1, "inconsistent physical work")
            yield layout, frame, sizes[layout], *observations.pop()


def report(ledger):
    receipt = ledger.read_bytes()
    data = json.loads(gzip.decompress(receipt))
    result = published(data)
    require(checksum(receipt) == RECEIPT, "published archive changed")
    print("# Weighted positive closure on synthetic disk bases\n")
    print(f"Worker source `{SOURCE}`. Tree `{TREE}`.\n")
    print(f"Receipt SHA-256 `{RECEIPT}`.\n")
    print(f"All {result['attempts']} checks returned the expected typed integer with no outer fallback.")
    print(f"All {result['comparisons']} case, policy and orientation groups agreed on logical work")
    print("across their measured layouts, frames, surfaces and repetitions.\n")
    rows = data["rows"]
    table(["Policy", "Baseline", "Fully certified", "Retained continuation"], diagnostics(rows))
    print("\n## Events by policy\n")
    print("Each entry gives a single execution's logical events. Unequal row and column")
    print("results appear in that order. A dash means the policy was outside the design.")
    print("OPT allows arbitrary two-sided meetings in the retained private prefix model.\n")
    table(["Case", "OPT", *BASE, *CONTACT], alternatives(rows))
    print("\n## Grouped contacts\n")
    print("Explicit cells include the exceptions submitted to the continuation, even if")
    print("later evidence resolved them before their turn. Peak is the largest operator")
    print("charge in bytes across all measured variants of that case. The ratio is events / OPT.\n")
    table(["Case", "Cells", "COUNT", "Explicit", "Edges", "Events", "Ratio", "Reserved",
           "Redeemed", "Peak"], groups(rows))
    print("\n## Overlapping hub, 32,768 × 32,768 endpoint IDs\n")
    print("Store sizes count all regular files in each fresh base. Frame counts are")
    print("advances in the retained frame. Lanes count advances in compressed ID lanes.")
    print("Plain, gap and shared count projected frames. Fallback refers only to projection.")
    print("Each line represents eight observations with identical work and peak charges.\n")
    table(["Layout", "Reader", "Store bytes", "Seeks", "Frame", "Lanes", "Plain", "Gap",
           "Shared", "Fallback", "Peak"], physical(data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    report(parser.parse_args().ledger)
