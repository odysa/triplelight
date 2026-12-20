#!/usr/bin/env python3
"""Fresh-start ABBA with strict pre/post answer checks and separate admission cost."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import statistics
import time
from run_queries import run, server
from workload import SUITES


def variants():
    # Previously unseen constants exercise reuse across requests without caching answers.
    tree, ranges, anti = [q for _, q in SUITES["bsbm"][1]]
    return [
        ("tree_CA", tree.replace("#US", "#CA")),
        ("range_overlap", ranges.replace("2026-02-", "2026-03-")
                                .replace("2026-04-01T00:00:00", "2026-05-01T00:00:00", 1)
                                .replace("2026-04-", "2026-07-")),
        ("anti_type31", anti.replace("ProductType0", "ProductType31")),
    ]


def rankings():
    """Stress ties, offsets and the high-cardinality fallback on the same groups."""
    name, q = SUITES["bsbm"][1][1]
    return [
        (name, q),
        variants()[1],
        ("reversed", q.replace("DESC(", "ASC(").replace("LIMIT 10", "OFFSET 50 LIMIT 20")),
        ("single", q.replace(" ?product LIMIT 10", " LIMIT 11")),
        ("product_first", q.split("ORDER BY")[0] + "ORDER BY ?product LIMIT 10"),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("stores", help="store path containing a literal {suite} placeholder")
    parser.add_argument("output", type=Path)
    parser.add_argument("--stats", action="store_true")
    parser.add_argument("--small", action="store_true", help="aggregate stress cases and parameter variants only")
    parser.add_argument("--only", nargs="+", metavar="NAME",
                        help="restrict the run to these named stress cases or parameter variants")
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("need at least one timed run")
    suites = {}
    for suite, (_, queries) in SUITES.items():
        if suite == "bsbm":
            queries = queries + variants()
        if args.small:
            queries = [(n, q) for n, q in queries if "GROUP BY" in q]
        if args.only:
            queries = [(n, q) for n, q in queries if n in args.only]
        if queries:
            suites[suite] = queries
    missing = set(args.only or ()) - {n for queries in suites.values() for n, _ in queries}
    if missing:
        parser.error("unknown or excluded cases: " + ", ".join(sorted(missing)))
    bins = {"A": args.baseline.resolve(), "B": args.candidate.resolve()}
    report = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "boot": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        "kernel": platform.release(),
        "binary_sha256": {k: hashlib.sha256(b.read_bytes()).hexdigest() for k, b in bins.items()},
        "stats": args.stats,
        "queries": {},
    }
    partial = args.output.with_suffix(".partial")
    for suite, queries in suites.items():
        store = Path(args.stores.format(suite=suite))
        for label in "ABBA":
            print(suite, label, flush=True)
            with server(bins[label], store, args.stats) as (url, pid):
                run(url, pid, queries, partial, args.runs)
            for name, stats in json.loads(partial.read_text()).items():
                row = report["queries"].setdefault(name, {"A": [], "B": [], "answer": stats["rows_sha256"]})
                if row["answer"] != stats.pop("rows_sha256"):
                    raise RuntimeError(f"answer mismatch {label} {name}")
                del stats["cache_entries_after_clear"]
                row[label].append(stats)
            args.output.write_text(json.dumps(report, indent=2) + "\n")
    partial.unlink()
    for name, row in report["queries"].items():
        a, b = [statistics.median(s["median_ms"] for s in row[k]) for k in "AB"]
        print(f"{name:28s} {a:.3f} {b:.3f} {a/b:.3f}x")


if __name__ == "__main__":
    main()
