"""Report the published successor panel, including the initial and repeated calls."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import median

import contact_demo as demo
from contact_activation import ARMS, SOURCE, verify
from contact_demo import require
from contact_report import table
from contact_retire_report import by_sweep

RECEIPT = "7d777f12db792640b6da354ce949eac0ca655b77e92ed190d1c8e7de7455c4b4"


def triple(row):
    return row["name"], row["frame"], row["sweep"], row["mode"], row["repetition"]


def quantile(values, percentile):
    return sorted(values)[(len(values) * percentile + 99) // 100 - 1] / 1e6


def latencies(rows, arms=ARMS):
    completed = Counter(triple(r) for r in rows if r["status"] == "ok")
    for mode in demo.FILES:
        for attempt in (0, 1):
            for arm in arms:
                selected = [r for r in rows if (r["arm"], r["mode"], r["repetition"]) == (arm, mode, attempt)]
                shared = [r for r in selected if completed[triple(r)] == len(arms)]
                timings = [r[f"{mode}_ns"] for r in shared]
                scheduled = [r["dispatch"][0]["scheduler_ns"] for r in shared]
                correct = sum(r["status"] == "ok" for r in selected)
                rate = correct * 1e9 / sum(r["wall_ns"] for r in selected)
                yield (mode, attempt + 1, arm, len(selected), correct, len(selected) - correct,
                       f"{rate:.2f}", len(shared), *(f"{quantile(timings, p):.3f}" for p in (50, 95, 99)),
                       f"{quantile(scheduled, 50):.3f}", f"{quantile(scheduled, 95):.3f}")


def comparisons(rows, arms, candidate):
    indexes = {arm: {triple(r): r for r in rows if r["arm"] == arm} for arm in arms}
    for mode in demo.FILES:
        for arm in arms:
            if arm == candidate:
                continue
            ratios = []
            rescued = lost = 0
            for key, before in indexes[arm].items():
                if before["mode"] != mode:
                    continue
                after = indexes[candidate][key]
                left, right = before["status"] == "ok", after["status"] == "ok"
                rescued += right and not left
                lost += left and not right
                if left and right:
                    timer = mode + "_ns"
                    ratios.append(after[timer] / before[timer])
            yield (mode, arm, rescued, lost, len(ratios), sum(r > 1 for r in ratios),
                   f"{median(ratios):.3f}", f"{max(ratios):.3f}")


def blocks(rows):
    for name in demo.DYNAMIC:
        frames = {r["frame"] for r in rows if r["name"] == name}
        for frame in sorted(frames):
            selected = [r for r in rows if r["name"] == name and r["frame"] == frame and r["status"] == "ok"]
            yield name, frame, selected, [[r for r in selected if r["arm"] == a] for a in ARMS]


def work(rows):
    for name, frame, selected, all_arms in blocks(rows):
        yield (name, frame, *(len(arm) for arm in all_arms), demo.shape_bounds(name),
               by_sweep(selected, "events"), by_sweep(selected, "edges"),
               *(by_sweep(arm, "pairs") for arm in all_arms),
               by_sweep(all_arms[1] + all_arms[2], "contact_paid"))


def scans(rows):
    for name, frame, _, (_, frontier, pivot) in blocks(rows):
        yield (name, frame, *(by_sweep(arm, "contact_" + field)
                              for field in ("ordinal_checks", "local_hops", "jump_bytes")
                              for arm in (frontier, pivot)), by_sweep(pivot, "contact_promotions"))


def pressure(rows):
    for name, frame, _, all_arms in blocks(rows):
        yield (name, frame, *(by_sweep(arm, "peak_bytes", True) for arm in all_arms),
               *(by_sweep(arm, "contact_index_bytes") for arm in all_arms))


def report(path):
    content = path.read_bytes()
    data = json.loads(gzip.decompress(content))
    result = verify(data)
    require(demo.checksum(content) == RECEIPT, "published receipt changed")
    rows = data["rows"]
    print("# Sparse reverse witnesses and one promoted meeting\n")
    print(f"Worker revision `{SOURCE}`. Receipt SHA-256 `{RECEIPT}`.\n")
    print(f"The panel preserves all {len(rows)} attempts. R denotes retirement, F sparse first-label")
    print("successors and P one promoted meeting. Every completion matched the typed reference.\n")
    table(["R", "F", "P", "Matched requests"], [(*k.split("/"), v) for k, v in sorted(result["matched"].items())])
    print("\n## Request and scheduler diagnostics\n")
    print("The rate divides correct completions by summed supervisor request wall seconds,")
    print("including timeouts. Common identifies requests completed on all three plans.")
    print("Nearest-rank percentiles in milliseconds use only this common subset. The first")
    print("three percentiles use the worker surface timer. The last two use scheduler time.")
    print("Calls 1 and 2 share a worker. The OS cache was uncontrolled and disk builds ran")
    print("before querying. These pooled local measurements describe this fixed case mix.\n")
    table(["Mode", "Call", "Plan", "Total", "Correct", "Timeout", "Rate", "Common",
           "p50", "p95", "p99", "Sched p50", "Sched p95"], latencies(rows))
    print("\n## Explicit decisions and traversal work\n")
    print("Correct counts have denominator eight per plan. Unequal results appear in row / column")
    print("order. A dash indicates no completion. OPT is the minimum arbitrary-meeting prefix cost.")
    print("All matched completions had identical event and edge counts. Paid decisions bought at")
    print("least one residual event on each observed successor plan.\n")
    table(["Case", "Reader", "R ok", "F ok", "P ok", "OPT", "Events", "Edges",
           "R explicit", "F explicit", "P explicit", "Paid"], work(rows))
    print("\n## Roster work\n")
    print("Checks count returned live positions, including positive skips. Hops count local")
    print("reverse-arrival links traversed before compression. Jump bytes count the resulting")
    print("reserved link capacity across layers. Promotions count selected witnesses.\n")
    table(["Case", "Reader", "F checks", "P checks", "F hops", "P hops",
           "F jump bytes", "P jump bytes", "Promotions"], scans(rows))
    print("\n## Operator memory\n")
    print("Maximum charged bytes and the initial optional index reservation in bytes are shown")
    print("for completed attempts. The peak includes dynamic table growth. Index and peak")
    print("charges overlap. Neither measures whole-process resident memory.\n")
    table(["Case", "Reader", "R peak", "F peak", "P peak", "R index", "F index", "P index"],
          pressure(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    report(parser.parse_args().ledger)
