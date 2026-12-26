#!/usr/bin/env python3
"""Verify one frozen same-boot campaign and emit its complete lifecycle and query tables."""
import argparse
from collections import Counter
import csv
from io import StringIO
import json
from pathlib import Path
import re
from statistics import median

from audit import STATES, decode, latency, read, require, summary
from inputs import MODES, sha, texts
from prep import MANIFEST, expected_answers, verify_receipt


def columns(samples):
    return {s: samples["outcomes"].get(s, 0) for s in sorted(STATES)}


def duration_ms(value):
    if not value:
        return None
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(ns|µs|ms|s)", value)
    require(match, "unexpected native startup unit")
    return float(match[1]) * {"ns": 1e-6, "µs": 1e-3, "ms": 1, "s": 1e3}[match[2]]


def lifecycle(p, starts, metrics, mode):
    readers = [r["modes"][mode] for r in starts]
    ready = [r["ready_ns"] / 1e6 if mode == "http" else duration_ms(r.get("ready")) for r in readers
             if r.get("ready_ns") or r.get("ready")]
    rss = [r.get("sampled_rss", r.get("peak_rss", 0)) for r in readers]
    side = [sum(r["side_files"].values()) for r in readers if "side_files" in r]
    builds = [r["build"] for r in starts if r["build"]["status"] == "ok"]
    durable = median(metrics["bytes"]) if builds else None
    complete = durable + median(side) if side and durable is not None else None
    return dict(distinct=p["distinct"], input_lines=p["lines"], starts=len(starts),
                built=len(builds), verified=metrics["verified"], base_bytes=durable,
                base_bpt=metrics.get("bytes_per_triple"),
                store_bpt=complete / p["distinct"] if complete and p["distinct"] else None,
                base_plus_side_files_bytes=complete, input_per_s=metrics.get("input_per_s"),
                triples_per_s=metrics.get("triples_per_s"),
                build_peak_rss=metrics.get("peak_rss"), scratch_peak_sample=metrics.get("peak_visible_scratch"),
                build_ms=median(b["ns"] for b in builds) / 1e6 if builds else None,
                ready_ms=median(ready) if ready else None, reader_rss=max(rss) or None,
                reader_rss_sampling="sample" if mode == "http" else "wait4")


def paired(left, right):
    """Only compute a ratio when all warm slots on both sides are verified."""
    a = [slot for slots in left for slot in slots[2:]]
    b = [slot for slots in right for slot in slots[2:]]
    if len(a) != len(b) or not a or any(slot["status"] != "completed" for slot in a + b):
        return None, None, None
    before, after = (median(slot["ns"] for slot in group) / 1e6 for group in (a, b))
    return before, after, after / before


def aligned(control, candidate, phase, references):
    """Keep a query only if every scheduled call in this phase passed on both sides."""
    window = {"first": slice(0, 1), "warm": slice(2, None)}[phase]
    require(control and len(control) == len(candidate), "missing paired start")
    order = list(control[0])
    require(all(set(group) == set(order) for group in control + candidate), "unpaired queries")
    matched = [[], []]
    support = Counter()
    # Some plain-RDF adaptations of LUBM yield byte-identical queries.
    # Keep all requests above, and separately price each distinct text once.
    by_text = {}
    for name in order:
        sides = [[call for group in starts for call in group[name][window]] for starts in (control, candidate)]
        require(sides[0] and len(sides[0]) == len(sides[1]), "unpaired phase")
        left, right = [all(c["status"] == "completed" for c in side) for side in sides]
        support[left, right] += 1
        group = by_text.setdefault(references[name]["query"], [])
        group.append([sum(c["ns"] for c in side) for side in sides] if left and right else None)
        if left and right:
            for series, side in zip(matched, sides):
                series.extend(side)
    summary = dict(assigned_queries=len(order), matched=support[True, True], control_only=support[True, False],
                   candidate_only=support[False, True], neither=support[False, False], matched_calls=len(matched[0]))
    for label, calls in zip(("control", "candidate"), matched):
        stats = latency(calls)
        for key in ("sum_ms", "query_qps", "p50_ms", "p95_ms", "p99_ms"):
            summary[label + "_" + key] = stats.get(key)
    a, b = (sum(c["ns"] for c in side) for side in matched)
    summary["time_ratio"] = b / a if a else None
    complete = [group for group in by_text.values() if None not in group]
    a, b = [sum(sum(times[i] for times in group) / len(group) for group in complete) for i in range(2)]
    summary.update(assigned_texts=len(by_text), matched_texts=len(complete), text_weighted_time_ratio=b / a if a else None)
    return summary


def rows(label, item, data, tables):
    metrics = summary(data)
    plan = data["plan"]
    suite = plan["suite"]
    arms = plan["arms"]
    baseline = item.get("control")
    if item["purpose"] == "timing":
        require(plan["version"] >= 2 and baseline in arms and plan["trials"] % 2 == 0, "paired starts")
    else:
        require(item["purpose"] in {"pilot", "qualification"} and not baseline, "untimed schedule")
    require(set(plan["modes"]) == set(MODES), "mode coverage")
    for arm in arms:
        starts = [r for r in data["records"] if r["arm"] == arm]
        control = [r for r in data["records"] if r["arm"] == baseline]
        for mode in plan["modes"]:
            key = dict(panel=label, suite=suite, arm=arm, mode=mode)
            m = metrics[arm][mode]
            tables["lifecycle"].append({**key, **lifecycle(plan, starts, metrics[arm], mode),
                                        **columns(m["all"]), "scheduled": m["all"]["attempts"]})
            if not baseline:
                continue
            for phase in ("first", "warm"):
                part = m[phase]
                tables["latency"].append({**key, "phase": phase, "scheduled": part["attempts"], **columns(part),
                                          **{k: part.get(k) for k in ("p50_ms", "p95_ms", "p99_ms",
                                                                      "sum_ms", "query_qps")}})
            if arm == baseline:
                continue
            left, right = [[r["modes"][mode]["queries"] for r in group] for group in (control, starts)]
            for phase in ("first", "warm"):
                common = aligned(left, right, phase, plan["references"])
                tables["aligned"].append({**key, "control": baseline, "phase": phase, **common})
            for query in plan["order"]:
                def calls(group):
                    return [r["modes"][mode]["queries"][query] for r in group]
                before, after = calls(control), calls(starts)
                a, b, ratio = paired(before, after)
                valid = [slot for slots in after for slot in slots[2:]]
                estimates = [paired([x], [y])[2] for x, y in zip(before, after, strict=True)]
                tables["per_query"].append({**key, "control": baseline, "query": query, **columns(latency(valid)),
                                            "control_median_ms": a, "median_ms": b, "ratio": ratio,
                                            "slow_starts": sum(x > 1 for x in estimates) if ratio else None,
                                            "paired_starts": len(estimates) if ratio else 0})


def render(table):
    stream = StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(table[0]), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    for row in table:
        writer.writerow({k: f"{v:.9g}" if isinstance(v, float) else v for k, v in row.items()})
    return stream.getvalue()


def settings(plan):
    keys = ("version", "trials", "warm", "modes", "threads", "cache_mib", "build_mib",
            "timeout_s", "batch_timeout_s")
    return {key: plan[key] for key in keys}


def campaign(root, *, eight=(), manifest=None, pending=None):
    # Registration passes a prospective manifest and source files. Check all
    # commitments and recompute tables before writing anything to the campaign.
    if manifest is None:
        manifest = decode((root / "campaign.json").read_bytes())
    receipts = {str(f.relative_to(root)): f for f in root.rglob("*.json.gz")}
    if pending:
        require(receipts.keys().isdisjoint(pending), "duplicate receipt")
        receipts.update(pending)
    require(set(eight) <= manifest["panels"].keys(), "unknown eight-suite panel")
    tables = {key: [] for key in ("lifecycle", "latency", "per_query", "aligned")}
    references = {}
    totals = {}
    intervals = []
    for label, item in manifest["panels"].items():
        outcomes = Counter()
        previous = 0
        if label in eight:
            require(item["cases"].keys() == MANIFEST["fixtures"].keys(), "eight-suite coverage")
        for suite, entry in item["cases"].items():
            name = label + "/" + suite + ".json.gz"
            require(name in receipts and sha(receipts[name]) == entry["sha256"], "receipt identity")
            path = receipts.pop(name)
            if label in eight:
                verify_receipt(path, suite, MANIFEST["fixtures"][suite], expected_answers(suite, texts(suite)))
            data = read(path)
            p = data["plan"]
            require(p["suite"] == suite and p["host"] == manifest["host"], "fixture and boot")
            require(p["main"] == manifest["main"] and p["candidate"] == item["candidate"], "frozen binaries")
            require(p["arms"] == entry["arms"], "declared arms")
            require(settings(p) == item["settings"], "panel schedule")
            provenance = (p["source"], p["source_bytes"], p["lines"], p["distinct"], p["references"])
            require(references.setdefault(suite, provenance) == provenance, "input or ARQ changed")
            require(previous <= data["records"][0]["start_ns"], "panel overlap")
            previous = data["records"][-1]["end_ns"]
            rows(label, item, data, tables)
            for start in data["records"]:
                intervals.append((start["start_ns"], start["end_ns"]))
                for mode in start["modes"].values():
                    outcomes.update(call["status"] for group in mode["queries"].values() for call in group)
        require(dict(outcomes) == item["outcomes"], "failure denominator")
        totals[label] = dict(outcomes)
    intervals.sort()
    require(all(left[1] <= right[0] for left, right in zip(intervals, intervals[1:])), "campaign overlap")
    require(not receipts, "extra receipt")
    return totals, {k + ".tsv": render(v) for k, v in tables.items() if v}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--write", action="store_true", help="regenerate all derived tables")
    cli.add_argument("--eight", action="append", default=[], metavar="PANEL",
                     help="require all eight pinned inputs and exact historical Jena references for PANEL")
    args = cli.parse_args()
    totals, files = campaign(args.root, eight=args.eight)
    for path, body in files.items():
        target = args.root / path
        if args.write:
            target.write_text(body)
        else:
            require(target.read_text() == body, f"table drift in {path}")
    print(json.dumps(totals, sort_keys=True))


if __name__ == "__main__":
    main()
