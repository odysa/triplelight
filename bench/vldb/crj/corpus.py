#!/usr/bin/env python3
"""Replay the complete CRJ sweep. Treat eligibility as a measured cohort, never a success filter."""
import argparse
from collections import Counter, defaultdict
import gzip
from pathlib import Path
import sys

import corpus_pack as cp
from corpus_pack import POLICIES, RESULTS, digest, encoded, identity, parse, pinned, require, wd
import audit
import observe

BASE = "full-crjmain-{}-base"
OBSERVER = "full-crjobserve-ids-observe"
TRAINING = RESULTS / "crj-training/campaign.json"
TRAINING_HASH = "48f8d568c4825ea9f368a4287d9b7fa19bd84efe32309b60c08f57ae201a858a"
SOURCES = {"crjmain": "8627e703a1f897a7360f9139994cb28000a8c15a",
           "crj1": "83c9f768a2339058bbb1a0d44c41803fffdf7194",
           "crjobserve": "25b1457a6c0e9e54d1c515c24a7c83a0874c8b4f"}


def load(folder):
    runs, digests = {}, {}
    for path in sorted(folder.glob("*.json.gz")):
        raw = gzip.decompress(path.read_bytes())
        tag = path.name.removesuffix(".json.gz")
        run = parse(raw)
        cp.validate(run, tag)
        require(raw == encoded(run), "noncanonical receipt")
        runs[tag], digests[tag] = run, digest(raw)
    return runs, digests


def schedule(runs):
    """Require common exposure, one attempt ledger per run and an earlier matching gate."""
    require({BASE.format("ids"), BASE.format("http"), OBSERVER} <= runs.keys(), "incomplete controls")
    training = pinned(TRAINING, TRAINING_HASH)["binaries"]
    host, builds, seen, last = set(), {}, set(), 0
    for tag, run in sorted(runs.items(), key=lambda p: p[1]["utc_seconds"]["started"]):
        suite, label, _, policy = identity(tag)
        host.add((run["boot_sha256"], run["kernel"]))
        build = run["build"]
        require(builds.setdefault(label, build) == build, "binary changed within one revision")
        if label in SOURCES:
            require(build["source"] == SOURCES[label], "unexpected source")
        if label in ("crjmain", "crj1"):
            variant = "main" if label == "crjmain" else "release"
            require(all(training[m][variant] == binary for m, binary in build["workers"].items()),
                    "worker differs from training")
        times = run["utc_seconds"]
        require(times["started"] >= last, "overlapping coverage jobs")
        last = times["complete"]
        samples = run["evidence"]["inputs_sha256"]["samples.jsonl"]
        require(samples not in seen, "duplicate attempt ledger")
        seen.add(samples)
        if suite == "full":
            if policy not in ("base", "observe"):
                require(runs[OBSERVER]["utc_seconds"]["complete"] <= times["started"], "late cohort freeze")
            gate = f"gate-{label}-{'ids' if policy == 'observe' else 'both'}-{policy}"
            require(gate in runs and runs[gate]["utc_seconds"]["complete"] <= times["started"],
                    "missing or late matching gate")
    require(len(host) == 1, "boot or kernel changed")
    return builds


def reference_sets(jena):
    gate = pinned(cp.GATE, cp.GATE_HASH)
    wd.validate(gate)
    links = pinned(cp.LINKS, cp.LINKS_HASH)
    refs = {"gate_jena": gate["modes"]["jena"]["outcomes"], "link_hdt": links["answers"]}
    checksums = dict(gate_jena=cp.GATE_HASH, link_hdt=cp.LINKS_HASH)
    if jena is not None:
        raw = jena.read_bytes()
        data = parse(raw)
        wd.validate(data)
        require(data["suite"] == "full" and data["graph"] == wd.DERIVED and list(data["modes"]) == ["jena"]
                and data["budgets"] == gate["budgets"]
                and data["modes"]["jena"]["worker_sha256"] == gate["modes"]["jena"]["worker_sha256"],
                "expected same-variant Jena with the gate worker and heap")
        refs["full_jena"] = data["modes"]["jena"]["outcomes"]
        checksums["full_jena"] = digest(raw)
    return refs, checksums


def observer_report(run, links):
    frozen = pinned(RESULTS / "crj-reference/static.json", observe.STATIC_SHA256)
    keys = run["evidence"]["modes"]["ids"]["outcomes"]
    require(list(frozen["records"]) == list(keys), "static case order")
    batches = {k: [observe.batch(b) for b in rows] for k, rows in run["observations"].items()}
    observed = dict(suite="full", mode="ids", outcomes=keys, batches=batches)
    summary = observe.report(frozen, [observed], {})
    active = summary["observed_union"]
    missing = summary["candidates_without_eligible"]
    return dict(static_sha256=observe.STATIC_SHA256, active=active, unexpected=summary["unexpected"],
                missing={k: audit.status(keys[k]) for k in missing},
                unreferenced_active=sorted(set(active) - links.keys()), counts=summary["summaries"]["ids"],
                batches={k: batches[k] for k in active})


def distribution(ns):
    values = sorted(ns)
    out = dict(n=len(values), sum_ns=sum(values))
    for p in (50, 95, 99):
        out[f"p{p}_ns"] = values[(len(values) * p - 1) // 100] if values else None
    return out


def coverage(run, mode, selected):
    records = run["evidence"]["modes"][mode]["outcomes"]
    clocks = run["clocks"][mode]
    out = audit.coverage(records, selected)
    out["typed_clock"] = distribution(clocks[k][1] for k in selected if isinstance(records[k], list))
    out["attempt_wall"] = distribution(clocks[k][0] for k in selected)
    return out


def sensitivity(total_ns, removed_ns):
    """Counterfactual with every other interval held fixed. The outer clock has 1 s resolution."""
    require(0 <= removed_ns <= total_ns + 10**9, "invalid sensitivity inputs")
    remaining = total_ns - removed_ns
    return dict(total_ns=total_ns, removed_ns=removed_ns,
                fraction=round(removed_ns / total_ns, 8) if total_ns else None,
                fixed_rest_ceiling=round(total_ns / remaining, 8) if remaining > 0 else None)


def summarize(run, active, refs):
    mode = identity(run["tag"])[2]
    worker = run["evidence"]["modes"][mode]
    records, clocks = worker["outcomes"], run["clocks"][mode]
    times = run["utc_seconds"]
    seconds = times["complete"] - times["started"]
    overall = coverage(run, mode, records)
    segments = worker["segments"]
    resources = dict(starts=worker["starts"], restarts=worker["starts"] - 1,
                     peak_bytes=max(s["peak_bytes"] for s in segments),
                     reasons=Counter(s["reason"] for s in segments))
    for k in wd.METRICS[1:]:
        resources[k] = sum(s[k] for s in segments) if all(s[k] is not None for s in segments) else None
    by_status = defaultdict(list)
    for key, value in records.items():
        by_status[audit.status(value)].append(clocks[key][0])
    sizes = cp.counts.summarize(mode, worker, run["counts"][mode])
    subsets = {name: coverage(run, mode, keys) for name, keys in audit.groups(records, None).items()
               if name != "all"}
    subsets["active"] = coverage(run, mode, active)
    eligible = subsets["active"]
    bounds = dict(typed=sensitivity(overall["typed_clock"]["sum_ns"], eligible["typed_clock"]["sum_ns"]),
                  job=sensitivity(seconds * 10**9, eligible["attempt_wall"]["sum_ns"]))
    return dict(sensitivity=bounds, utc_seconds=times, controls=run["flags"], resources=resources, all=overall, subsets=subsets,
                elapsed_s=seconds, submitted_per_s=round(len(records) / seconds, 6),
                typed_per_s=round(overall["complete"] / seconds, 6),
                wall_by_status={k: distribution(v) for k, v in by_status.items()},
                known_counts=sizes["by_status"],
                references={name: audit.join(ref, records, ref.keys()) for name, ref in refs.items()})


def paired(a, b, mode, keys):
    left, right = (run["evidence"]["modes"][mode]["outcomes"] for run in (a, b))
    out = audit.join(left, right, keys)
    out["gained"] = [k for k in keys if isinstance(left[k], str) and isinstance(right[k], list)]
    out["lost"] = [k for k in keys if isinstance(left[k], list) and isinstance(right[k], str)]
    shared = [k for k in keys if isinstance(left[k], list) and left[k] == right[k]]
    old, new = (run["clocks"][mode] for run in (a, b))
    out["left_typed_clock"] = distribution(old[k][1] for k in shared)
    out["right_typed_clock"] = distribution(new[k][1] for k in shared)
    out["left_wall"] = distribution(old[k][0] for k in shared)
    out["right_wall"] = distribution(new[k][0] for k in shared)
    out["changes"] = {k: [audit.status(left[k]), audit.status(right[k])] for k in keys
                      if audit.status(left[k]) != audit.status(right[k])}
    delta = {k: new[k][1] - old[k][1] for k in shared}
    out["faster"] = sum(d < 0 for d in delta.values())
    out["slower"] = sum(d > 0 for d in delta.values())
    out["ties"] = len(delta) - out["faster"] - out["slower"]
    for name, sign in (("largest_losses_ns", 1), ("largest_gains_ns", -1)):
        subset = sorted((k for k in delta if delta[k] * sign > 0), key=lambda k: -sign * delta[k])
        out[name] = {k: delta[k] for k in subset[:10]}
    return out


def compare(a, b, active):
    mode = identity(b["tag"])[2]
    keys = list(a["clocks"][mode])
    other = [k for k in keys if k not in active]
    return dict(control=a["tag"], all=paired(a, b, mode, keys), active=paired(a, b, mode, active),
                outside=paired(a, b, mode, other))


def discrepancies(runs, refs):
    """Check all available answers, including cases outside every baseline intersection."""
    answers, sizes = defaultdict(dict), defaultdict(dict)
    for key, records in refs.items():
        for k, value in records.items():
            if isinstance(value, list):
                answers[k][key] = value
                sizes[k][key] = value[0]
    for tag, run in runs.items():
        for mode, worker in run["evidence"]["modes"].items():
            key = tag + "/" + mode
            rows = run["counts"][mode]["row_counts"]
            for (k, value), n in zip(worker["outcomes"].items(), rows, strict=True):
                if isinstance(value, list):
                    answers[k][key] = value
                if n is not None:
                    sizes[k][key] = n

    def conflicts(values):
        result = {}
        for k, readings in values.items():
            first = next(iter(readings.values()))
            if any(value != first for value in readings.values()):
                result[k] = readings
        return result

    return dict(typed=conflicts(answers), known_rows=conflicts(sizes))


def report(runs, digests, jena=None):
    builds = schedule(runs)
    refs, pins = reference_sets(jena)
    census = observer_report(runs[OBSERVER], refs["link_hdt"])
    active = census["active"]
    gates, full, comparisons, cross = {}, {}, {}, {}
    for tag, run in runs.items():
        suite, label, mode, policy = identity(tag)
        if suite == "gate":
            ref = refs["gate_jena"]
            gates[tag] = {m: audit.join(ref, w["outcomes"], ref.keys()) for m, w in run["evidence"]["modes"].items()}
            continue
        full[tag] = summarize(run, active, refs)
        if policy not in ("observe", "base"):
            baseline = f"full-crj6-{mode}-base" if policy == "integrated" else BASE.format(mode)
            require(baseline in runs, "missing same-interface baseline")
            comparisons[tag] = compare(runs[baseline], run, active)
        other = f"full-{label}-http-{policy}"
        if mode == "ids" and other in runs:
            left = run["evidence"]["modes"]["ids"]["outcomes"]
            right = runs[other]["evidence"]["modes"]["http"]["outcomes"]
            cross[f"{label}-{policy}"] = audit.join(left, right, left.keys())
    required = {f"full-crj1-{m}-{p}" for p in POLICIES for m in ("ids", "http")}
    return dict(format="crj-corpus-report-v1", packs_sha256=digests, references_sha256=pins, builds=builds,
                boot_sha256=runs[OBSERVER]["boot_sha256"], gates=gates, observation=census,
                full=full, pairs=comparisons, ids_vs_http=cross, pending=sorted(required - full.keys()),
                conflicts=discrepancies(runs, refs))


def regression_rows(runs, comparison, tag):
    """Print every outcome and clock, including capped, slower and lost answers."""
    mode = identity(tag)[2]
    a, b = runs[comparison["control"]], runs[tag]
    out_a, out_b = (r["evidence"]["modes"][mode]["outcomes"] for r in (a, b))
    print("case", "control", "candidate", "control_wall_ns", "candidate_wall_ns",
          "control_typed_ns", "candidate_typed_ns", "paired_delta_ns", sep="\t")
    for k in out_a:
        (wa, x), (wb, y) = (r["clocks"][mode][k] for r in (a, b))
        matched = isinstance(out_a[k], list) and out_a[k] == out_b[k]
        print(k, audit.status(out_a[k]), audit.status(out_b[k]), wa, wb, x or "", y or "",
              y - x if matched else "", sep="\t")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--jena", type=Path, help="same-variant full Jena wdbench-typed-v1 pack")
    parser.add_argument("--complete", action="store_true", help="require all six policies in both modes")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", type=Path, help="reproduce this report byte for byte")
    mode.add_argument("--rows", metavar="TAG", help="emit every paired attempt as TSV")
    args = parser.parse_args()
    runs, digests = load(args.folder)
    result = report(runs, digests, args.jena)
    if args.verify:
        require(args.verify.read_bytes() == encoded(result), "report mismatch")
    elif args.rows:
        require(args.rows in result["pairs"], "no matching comparison")
        regression_rows(runs, result["pairs"][args.rows], args.rows)
    else:
        sys.stdout.buffer.write(encoded(result))
    if any(result["conflicts"].values()):
        raise SystemExit("wrong answer or row count, see conflicts")
    if args.complete and result["pending"]:
        raise SystemExit("incomplete policy matrix, see pending")


if __name__ == "__main__":
    main()
