#!/usr/bin/env python3
"""Replay the five and fifteen query producer trials without pooling protocols or interfaces."""
import argparse
from collections import Counter, defaultdict
import gzip
from pathlib import Path
import sys

import corpus
import corpus_cohort as cohort
import corpus_cohort_pack as panel
import corpus_controls as v2
import corpus_trial_exposure as exposure
from corpus_pack import digest, encoded, parse, require, same

GATES = {"gate-crj6-both-base": "main", "gate-crj9-both-integrated": "release"}
CHANNELS = ("batches", "factor_stats", "support_stats", "closed_stats")
SUPPORT_KEYS = ("c2rpqs/152", "c2rpqs/273", "c2rpqs/6")
CLOSED_KEYS = ("paths/201",)
PAIRS = {
    "timing": (("main", "disabled"), ("disabled", "auto"), ("auto", "integrated"), ("main", "integrated")),
    "filtered": (v2.SUPPORT, v2.CLOSED[:2], v2.CLOSED[1:], v2.CLOSED[::2]),
    "additional": (v2.SUPPORT, v2.CLOSED[:2], v2.CLOSED[1:], ("main", "integrated"),
                   ("support-bits", "integrated"), ("closed-components", "integrated")),
    "answers": (("main", "auto"), ("auto", "integrated"), ("main", "integrated")),
}


def normalized(row, channels=CHANNELS):
    """Only remove clocks and byte high-water marks from the diagnostic comparison."""
    omit = {"scheduler_ns", "probe_ns", "elapsed_ns", "peak_bytes", "support_bytes"}
    return {name: [{k: v for k, v in record.items() if k not in omit} for record in row[name]]
            for name in channels if row.get(name)}


def pair(groups, left, right, mode, diagnostic, keys):
    # An abort can change a worker's local start number, never its assigned
    # query slot. Preserve every status transition, including two failures.
    rows = {arm: [r for r in groups[arm] if r["id"] in keys] for arm in (left, right)}
    transitions = defaultdict(Counter)
    require(len(rows[left]) == len(rows[right]), "unpaired attempts")
    for a, b in zip(rows[left], rows[right]):
        require(all(a[k] == b[k] for k in ("id", "block", "repeat")), "unpaired slots")
        transitions[a["id"]][a["status"] + "->" + b["status"]] += 1
    require(set(transitions) == set(keys), "missing comparison")
    result = dict(control=left, treatment=right, transitions=transitions)
    if not diagnostic:
        result["timing"] = cohort.timed(rows, mode, keys, control=left)
        result["assigned_wall"] = exposure.partition(groups[left], groups[right], keys)
        result["sensitivity"] = exposure.sensitivity(rows[left], rows[right], result["timing"]["common"], mode)
    return result


def comparisons(meta, groups, phase):
    selected = list(meta["query_sha256"])
    out = {}
    for left, right in PAIRS[phase]:
        keys = SUPPORT_KEYS if left in v2.SUPPORT else CLOSED_KEYS if left in v2.CLOSED else selected
        out[f"{left}/{right}"] = pair(groups, left, right, meta["mode"], meta["diagnostics"], keys)
    return out


def diagnostics(summary, groups, phase):
    # Leave the operators in separate units. A component-filter edge, a
    # support-list read and a traversal event do not have interchangeable costs.
    for arm, rows in groups.items():
        records = {r["id"]: normalized(r) for r in rows}
        require(len(records) == len(rows), "duplicate diagnostic")
        summary["arms"][arm]["normalized"] = records
    if phase == "additional":
        evidence = summary["arms"]
        checks = {}
        for channel, arm, keys in (("support_stats", "support-bits", SUPPORT_KEYS),
                                   ("closed_stats", "closed-components", CLOSED_KEYS)):
            for key in keys:
                before = evidence[arm]["normalized"][key].get(channel)
                after = evidence["integrated"]["normalized"][key].get(channel)
                checks[key] = "missing" if not before or not after else "same" if same(before, after) else "changed"
        summary["integrated_producer_work"] = checks


def read_run(path, tag):
    raw = gzip.decompress(path.read_bytes())
    run = parse(raw)
    require(raw == encoded(run) and run["tag"] == tag, "subgroup receipt identity")
    return run, digest(raw)


def synchronized(campaigns):
    result = {}
    for phase in ("additional", "answers"):
        twins = [tag for tag in v2.TAGS if tag.startswith(phase + "-") and tag in campaigns]
        if len(twins) != 2:
            continue
        left, right = (campaigns[tag]["arms"] for tag in twins)
        for arm in left:
            a, b = (block[arm]["normalized"] for block in (left, right))
            changed = [k for k in a if not same(a[k], b[k])]
            if changed:
                result[f"{phase}/{arm}"] = changed
    return result


def verify_gates(runs):
    builds = corpus.schedule(runs)
    workers = v2.workers()
    for tag, role in GATES.items():
        label = tag.split("-")[1]
        require(tag in runs and builds[label]["source"] == v2.SOURCES[label]
                and builds[label]["workers"] == {m: arm[role] for m, arm in workers.items()},
                "missing producer gate or changed build")
    return max(runs[tag]["utc_seconds"]["complete"] for tag in GATES)


def controls(folder):
    """Verify separate gate receipts without changing the full sweep pack set."""
    runs, receipts = corpus.load(folder)
    gates, hashes = corpus.load(folder / "extensions/gates")
    require(gates.keys() == GATES.keys() and hashes.keys() == GATES.keys(), "wrong extension gates")
    require(all(receipts.get(tag, h) == h for tag, h in hashes.items()), "conflicting sweep gate")
    return runs | gates, receipts | hashes


def report(folder):
    runs, receipts = controls(folder)
    observer = runs[corpus.OBSERVER]
    inputs = v2.inputs(observer)
    refs = inputs["checked-v2.json"]["answers"]
    latest = verify_gates(runs)
    answers = refs.copy()
    sizes = {k: v[0] for k, v in refs.items()}
    campaigns, hashes, issues = {}, {}, defaultdict(list)
    boots, preparations, samples = set(), set(), set()
    panels = defaultdict(dict)
    windows = [r["utc_seconds"] for r in runs.values()]
    for tag, run in runs.items():
        if not tag.startswith("full-"):
            continue
        for worker in run["evidence"]["modes"].values():
            for key, outcome in worker["outcomes"].items():
                if key in refs and isinstance(outcome, list):
                    require(same(outcome, refs[key]), "full run disagrees with independent answer")
    for directory, tags in (("cohorts", panel.TAGS), ("worker-age", panel.AGE_TAGS)):
        for path in (folder / directory).glob("*.json.gz"):
            tag = path.name.removesuffix(".json.gz")
            require(tag in tags, "unexpected earlier trial")
            run, _ = read_run(path, tag)
            panel.validate(run, tag, observer)
            windows.append(run["utc_seconds"])
            boots.add(run["trial_boot_sha256"])
    for path in sorted((folder / "extensions").glob("*.json.gz")):
        tag = path.name.removesuffix(".json.gz")
        require(tag in v2.TAGS, "unknown extension")
        run, hashes[tag] = read_run(path, tag)
        phase, mode = v2.TAGS[tag]
        require(run["utc_seconds"]["started"] >= latest, "late gate")
        windows.append(run["utc_seconds"])
        boots.add(run["trial_boot_sha256"])
        validated = panel.validate(run, tag, observer)
        meta, groups, _ = validated
        panels[phase][mode] = groups
        preparations.add(tuple(sorted(run["transfer_sha256"].items())))
        samples.add(digest(run["files"]["samples.jsonl"].encode()))
        stats = cohort.evaluate(run, observer, refs, {}, issues, answers, sizes, validated)
        stats["exposure"] = exposure.job(run, validated)
        stats["pairs"] = comparisons(meta, groups, phase)
        exposure.completion_bounds(stats, meta, groups)
        if meta["diagnostics"]:
            diagnostics(stats, groups, phase)
        campaigns[tag] = stats
    require(len(boots) == len(preparations) == 1 and len(samples) == len(campaigns),
            "inconsistent boot, preparation or ledger reuse")
    order = sorted(campaigns, key=lambda k: campaigns[k]["utc_seconds"]["started"])
    require(order == [k for k in v2.TAGS if k in campaigns], "changed trial order")
    windows.sort(key=lambda t: t["started"])
    require(all(a["complete"] <= b["started"] for a, b in zip(windows, windows[1:])), "overlapping jobs")
    return dict(format="crj-extensions-v1", packs_sha256=hashes, inputs_sha256=v2.INPUTS,
                references_sha256=v2.REFERENCES, sources=v2.SOURCES,
                controls_sha256={k: receipts[k] for k in (corpus.OBSERVER, *GATES)},
                campaigns=campaigns, issues=issues, work_differences=synchronized(campaigns),
                interfaces=exposure.matched_interfaces(panels),
                pending=[tag for tag in v2.TAGS if tag not in campaigns])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--write-inputs", type=Path)
    p.add_argument("--verify", type=Path)
    p.add_argument("--complete", action="store_true")
    args = p.parse_args()
    if args.write_inputs:
        require(not args.verify and not args.complete, "input reconstruction is a separate step")
        runs, _ = corpus.load(args.folder)
        corpus.schedule(runs)
        files = v2.inputs(runs[corpus.OBSERVER])
        args.write_inputs.mkdir()
        for name, data in files.items():
            (args.write_inputs / name).write_bytes(encoded(data))
        return
    result = report(args.folder)
    if args.verify:
        require(args.verify.read_bytes() == encoded(result), "extended report drift")
    else:
        sys.stdout.buffer.write(encoded(result))
    if result["issues"] or (args.complete and result["pending"]):
        raise SystemExit("extended validation incomplete, see report")


if __name__ == "__main__":
    main()
