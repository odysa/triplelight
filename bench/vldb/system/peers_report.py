#!/usr/bin/env python3
"""Replay a raw run or public ledger and report strict, order-balanced HTTP contrasts."""
import argparse
from collections import Counter, defaultdict
import gzip
import math
from pathlib import Path
from statistics import median
import sys

from peers import ENGINES, PASSES, encoded, require
from peers_audit import load


def rate(times):
    """Nearest-rank latency and request rate excluding gaps between requests."""
    if not times:
        return None
    values = sorted(times)
    return dict(samples=len(times), service_ns=sum(times), service_qps=round(len(times) * 1e9 / sum(times), 3),
                **{f"p{p}_ns": values[(len(values) * p - 1) // 100] for p in (50, 95, 99)})


def gm(ratios):
    return math.exp(math.fsum(math.log(t) for t in ratios) / len(ratios))


def series(records, label, name):
    return [row[label][name] for row in records if row.get(label) and row[label].get(name) is not None]


def resources(records):
    def stats(values):
        if not values:
            return None
        return dict(observations=len(values), median=median(values), maximum=max(values))

    def full_run_delta(key):
        for row in records:
            if "cause" in row:
                continue
            before, after = row["warmed"][key], row["end"][key]
            if None not in (before, after) and after >= before:
                yield after - before

    maxima = [max(r[k]["peak_bytes"] for k in ("ready", "warmed", "end", "final") if k in r)
              for r in records if any(k in r for k in ("ready", "final"))]
    return dict(load_s=stats(series(records, "build", "load_s")),
                optimization_s=stats(series(records, "build", "optimization_s")),
                physical_bytes=stats(series(records, "store", "physical")),
                logical_bytes=stats(series(records, "store", "logical")),
                ready_bytes=stats(series(records, "ready", "current_bytes")),
                lifetime_peak_bytes=stats(maxima),
                timed_window={k: stats(list(full_run_delta(k))) for k in ("cpu_usec", "read_bytes", "pgmajfault")})


def observed(records, samples):
    """Return medians only where both graph probes and all eight query responses matched."""
    cells = defaultdict(list)
    graphs = {}
    phases = defaultdict(Counter)
    counts = Counter()
    for family, row in samples:
        k, status = row["iteration"], row["status"]
        phases["probe" if k < 0 else "warmup" if k == 0 else "timed"][status] += 1
        if k < 0:
            graphs[row["index"]] = status
        else:
            cells[(family, row["id"])].append(row)
        if "count_term" in row:
            term = row["count_term"]
            counts[" ".join([status, term["type"], term.get("datatype", "(untyped)")])] += 1
    valid = set()
    for record in records:
        if "cause" not in record and graphs[record["index"]] == "ok":
            state = record.get("final", record["end"])
            if state["oom"] == state["oom_kill"] == 0:
                valid.add(record["index"])
    medians, exclusions, timed = {}, {}, []
    for key, rows in cells.items():
        reasons = {r["status"] for r in rows if r["status"] != "ok"}
        if any(r["index"] not in valid for r in rows):
            reasons.add("excluded_launch")
        if reasons:
            exclusions["/".join(key)] = sorted(reasons)
            continue
        launches = sorted({r["index"] for r in rows})
        pair = [[r["ns"] for r in rows if r["index"] == i and r["iteration"] > 0] for i in launches]
        require(len(pair) == 2 and all(len(t) == PASSES - 1 for t in pair), "incomplete paired cell")
        medians[key] = list(map(median, pair))
        timed.extend(pair[0] + pair[1])
    formats = Counter()
    for record in records:
        if files := record["build"].get("files"):
            formats[" ".join(f"{k}={files[k]['magic']}" for k in sorted(files))] += 1
    windows = [r["window_ns"] for r in records if r["index"] in valid and set(r["outcomes"]) == {"ok"}]
    summary = dict(launches=len(records), valid_launches=len(valid), outcomes=phases,
                   exact_windows=len(windows),
                   exact_window_qps=round(len(windows) * 9 * (PASSES - 1) * 1e9 / sum(windows), 3) if windows else None,
                   launch_stops=Counter(r["cause"] for r in records if "cause" in r),
                   count_terms=counts, formats=formats, resources=resources(records),
                   assigned_cases=len(cells), eligible_cases=len(medians), excluded=exclusions,
                   strict_timed=rate(timed))
    return summary, medians


def contrast(numerator, denominator, keys):
    """Balance each query, graph and mirrored launch. Positive speedup above one favors denominator."""
    if not keys:
        return None
    values = {}
    for key in sorted(keys):
        a, b = numerator[key], denominator[key]
        values[key] = [x / y for x, y in zip(a, b)]
    estimates = {k: gm(r) for k, r in values.items()}
    families = sorted({k[0] for k in estimates})
    return dict(cases=len(estimates), geomean=round(gm(list(estimates.values())), 6),
                launch_geomeans=[round(gm([r[k] for r in values.values()]), 6) for k in (0, 1)],
                leave_one_family_out={family: round(gm([v for (f, _), v in estimates.items() if f != family]), 6)
                                      for family in families if len(families) > 1},
                by_family={family: round(gm([v for (f, _), v in estimates.items() if f == family]), 6)
                           for family in families},
                faster_twice=sum(min(r) > 1 for r in values.values()),
                slower_twice=sum(max(r) < 1 for r in values.values()),
                slower=["/".join(k) for k, v in estimates.items() if v < 1],
                by_case={"/".join(k): round(v, 6) for k, v in estimates.items()})


def report(data):
    starts, samples = data["starts"], data["samples"]
    plan = data["plan"]
    groups = defaultdict(list)
    for row in samples:
        launch = starts[row["index"]]
        groups[launch["arm"]].append((launch["family"], row))
    table, measured = {}, {}
    for arm in ENGINES:
        table[arm], measured[arm] = observed([r for r in starts if r["arm"] == arm], groups[arm])
    for arm in ("base", "candidate"):
        layout = defaultdict(list)
        for row in starts:
            i = str(row["index"])
            if row["arm"] == arm and i in data["layouts"]:
                entry = data["layouts"][i]
                bpt = round(entry["logical_bytes"] / entry["triples"], 6) if entry["triples"] else None
                layout[row["family"]].append(dict(entry, launch=row["index"], bytes_per_triple=bpt))
        table[arm]["layouts"] = layout
    common = set.intersection(*(set(cells) for cells in measured.values()))
    pairs = {}
    for denominator in ("candidate", "base"):
        for numerator in ENGINES:
            if numerator == denominator or (denominator == "base" and numerator == "candidate"):
                continue
            a, b = measured[numerator], measured[denominator]
            pairs[numerator + "/" + denominator] = dict(strict=contrast(a, b, a.keys() & b.keys()),
                                                        all_six=contrast(a, b, common))
    free = data["complete"]["free_bytes"]
    return dict(format="system-peers-report-v1", split=plan["split"], size=plan["size"],
                driver=plan["driver"], policy_sha256=plan["policy_sha256"], releases=plan["releases"],
                boot_sha256=plan["boot_sha256"], launches=len(starts), slots_including_probes=len(samples),
                elapsed_ns=data["complete"]["ended_ns"] - plan["started_ns"],
                peak_observed_filesystem_delta=max([0] + [free - r["free_bytes"] for r in starts]),
                all_six_cases=len(common), servers=table, latency_ratios=pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--pack", type=Path, help="save a new public, replayable ledger")
    parser.add_argument("--verify", type=Path, help="compare a frozen report byte for byte")
    args = parser.parse_args()
    job = load(args.source)
    summary = encoded(report(job))
    if args.pack:
        with args.pack.open("xb") as stream:
            with gzip.GzipFile(fileobj=stream, filename="", mode="wb", mtime=0) as out:
                out.write(encoded(job))
        require(encoded(report(load(args.pack))) == summary, "public replay differs")
    if args.verify:
        require(args.verify.read_bytes() == summary, "report changed")
    else:
        sys.stdout.buffer.write(summary)


if __name__ == "__main__":
    main()
