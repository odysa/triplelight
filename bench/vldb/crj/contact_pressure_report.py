"""Summarize the published two-version contact memory diagnostic."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

import contact_demo as demo
import contact_pressure as pressure
from contact_demo import require
from contact_report import table

RECEIPT = "a7313e7c5563366ecda6103ccd4b95236c1a52a5a2fb24fd80dea7a82d0a298c"


def outcomes(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["version"], r["mode"], r["memory_mb"]].append(r)
    for (variant, mode, cap), items in sorted(groups.items()):
        statuses = Counter(r["status"] for r in items)
        streamed = sum(r["dispatch"][0]["contact_index_declined"] for r in items if r["status"] == "ok")
        yield variant, mode, cap, len(items), statuses["ok"], statuses["timeout"], streamed


def compare(rows):
    by_version = defaultdict(dict)
    for row in rows:
        name, frame, sweep, mode, cap, version, rep = pressure.identity(row)
        by_version[name, frame, sweep, mode, cap, rep][version] = row
    counts = Counter()
    for items in by_version.values():
        success = tuple(items[v]["status"] == "ok" for v in pressure.SOURCES)
        counts[success] += 1
        if all(success):
            old, new = (items[v]["dispatch"][0] for v in pressure.SOURCES)
            require(old["events"] == new["events"] and old["edges"] == new["edges"],
                    "purchases changed across completed versions")
            require(old["pairs"] >= new["pairs"], "more explicit cells")
    return counts


def sweep(values):
    a, b = [values[s] for s in ("row", "column")]
    return a if a == b else f"{a} / {b}"


def full(rows):
    for name in demo.SHAPES:
        sample = [r for r in rows if r["name"] == name and r["memory_mb"] == 128 and r["frame"] == "control"]
        require(len(sample) == 16 and all(r["status"] == "ok" for r in sample), "incomplete full-cap panel")
        peak = {}
        index = defaultdict(dict)
        for r in sample:
            log = r["dispatch"][0]
            v = r["version"]
            index[v][r["sweep"]] = log["contact_index_bytes"]
            peak[v] = max(peak.get(v, 0), log["peak_bytes"])
        log = sample[0]["dispatch"][0]
        yield (name, demo.expected(name), demo.shape_bounds(name), log["events"], log["pairs"],
               *(sweep(index[v]) for v in pressure.SOURCES), *(peak[v] for v in pressure.SOURCES))


def low(rows):
    for name in demo.SHAPES:
        frames = {r["frame"] for r in rows if r["name"] == name}
        for frame in sorted(frames):
            sample = [r for r in rows if r["name"] == name and r["memory_mb"] < 128 and r["frame"] == frame]
            require(len(sample) == 16, "incomplete low-cap panel")
            stats = []
            for version in pressure.SOURCES:
                completed = [r["dispatch"][0] for r in sample if r["version"] == version and r["status"] == "ok"]
                pairs = sorted({d["pairs"] for d in completed})
                stats.extend([len(completed), ", ".join(map(str, pairs)) if pairs else "—"])
            yield name, frame, sample[0]["memory_mb"], *stats


def report(path):
    receipt = path.read_bytes()
    data = json.loads(gzip.decompress(receipt))
    result = pressure.verify(data)
    require(demo.checksum(receipt) == RECEIPT, "published archive changed")
    rows = data["rows"]
    pairs = compare(rows)
    timed = [r for r in rows if r["status"] == "timeout"]
    require(set(r["status"] for r in rows) <= {"ok", "timeout"}, "unreported status")
    print("# Contact index memory pressure\n")
    print(f"Receipt SHA-256 `{RECEIPT}`.\n")
    print(f"All {result['attempts']} attempts are present. Completed requests match the typed integer")
    print("and ordered work checks. Each case uses one verified shared V6 store across both builds.\n")
    table(["Version", "Surface", "MiB", "Attempts", "Correct", "Timeout", "Completed via streaming"],
          outcomes(rows))
    print(f"\nMatched observations include {pairs[True, True]} with both answers,")
    print(f"{pairs[True, False]} with only links, {pairs[False, True]} with only ranges")
    print(f"and {pairs[False, False]} with neither. For completed pairs, the numbers of edges and events agree.\n")
    missing = sum(not r["dispatch"] for r in timed)
    print(f"{missing} of {len(timed)} timeouts lack a completed dispatch record.")
    print("No work counter is inferred for them.\n")
    print("## Full budget, control reader\n")
    print("Each row reports one execution's work and the highest charge in bytes per version.")
    print("Unequal index charges are shown in row then column order. The links version")
    print("allocates one ordinal per column plus a second map. The ranges version uses")
    print("the cheaper of a run list and individual links and reuses label ordinals.\n")
    table(["Case", "COUNT", "OPT", "Events", "Explicit", "Links index", "Ranges index",
           "Links peak", "Ranges peak"], full(rows))
    print("\n## Lower budget, both surfaces and sweeps\n")
    print("The correct columns count completions out of eight. Explicit cells are per completed request.")
    print("A dash indicates no completed observation. Every other attempt timed out.\n")
    table(["Case", "Reader", "MiB", "Links correct", "Links explicit", "Ranges correct",
           "Ranges explicit"], low(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    report(parser.parse_args().ledger)
