#!/usr/bin/env python3
"""Replay v3 subgroup receipts and expose the controls, paired slots and work comparisons."""
import argparse
from collections import defaultdict
from pathlib import Path
import sys

import corpus
import corpus_cohort as cohort
import corpus_cohort_pack as panel
import corpus_controls as v2
import corpus_extended as ext
import corpus_v3_controls as v3
import corpus_v3_costs as costs
import corpus_v3_pack as pack
from corpus_pack import digest, encoded, pinned, require, same

CHANNELS = (*ext.CHANNELS, "bridge_stats", "domain_stats")
BRIDGE = (("main", "disabled"), ("disabled", "integrated"), ("integrated", "extended"),
          ("bridge-scalar", "bridge-bits"), ("bridge-bits", "extended"), ("main", "extended"))
LABELS = (("main", "disabled"), ("disabled", "meeting"), ("meeting", "meeting_filter"),
          ("meeting_filter", "domain-scalar"), ("domain-scalar", "domain-bits"), ("main", "domain-bits"))
BASE = (("main", "disabled"), ("disabled", "paired"), ("paired", "meeting"))
COSTS = (*BASE, ("meeting", "defer-forward"), ("meeting", "defer-reverse"),
         ("meeting", "memo-meeting"), ("memo-meeting", "union-meeting"),
         ("union-meeting", "seal-meeting"), ("main", "seal-meeting"))
PRICES = (("meeting", "union-meeting"), ("union-meeting", "seal-meeting"),
          *(("seal-meeting", f"weighted{p}-meeting") for p in costs.PRICES))
PAIRS = {
    "bridge": BRIDGE, "bridgeTime": BRIDGE, "labels": LABELS, "labelsTime": LABELS,
    "costTime": COSTS, "pricedTime": PRICES,
    "costs": (*COSTS, *PRICES[2:], ("paired", "defer-direct"), ("meeting", "defer-reuse"),
              ("meeting", "defer-degree"), ("paired", "memo-paired"), ("memo-paired", "union-paired"),
              ("union-paired", "seal-paired"), *(("seal-paired", f"weighted{p}-paired") for p in costs.PRICES)),
    "extraTime": (("main", "disabled"), ("disabled", "extended"), ("main", "extended"),
                  v2.SUPPORT, v2.CLOSED[:2], v2.CLOSED[1:], v2.CLOSED[::2],
                  ("support-bits", "extended"), ("closed-components", "extended")),
}


def plan(observer):
    inputs = v3.inputs(observer)
    tags = {}
    for tag, (phase, mode) in v3.TAGS.items():
        keys, meta = v3.contract(tag, observer)
        group, arms = v3.PHASES[phase]
        slots = len(meta["schedule"])
        control = "meeting" if phase == "pricedTime" else "main"
        tags[tag] = dict(machine=v3.machine(tag), mode=mode, cohort=group, diagnostics=meta["diagnostics"], arms=arms,
                         control=control, workers=slots, attempts=len(keys) * slots,
                         config_sha256=digest(encoded(meta)))
    return dict(format="crj-v3-plan", driver=v3.DRIVER, sources=v3.SOURCES, packages_sha256=v3.PACKAGES,
                workers_sha256=v3.WORKERS, machines=v3.MACHINES, references_sha256=v2.REFERENCES,
                prefixes_sha256=cohort.PREFIXES_HASH, cohorts=inputs["groups-v3.json"], jobs=tags,
                scheduled_workers=sum(r["workers"] for r in tags.values()),
                scheduled_attempts=sum(r["attempts"] for r in tags.values()))


def comparisons(meta, groups, phase):
    output = {}
    for left, right in PAIRS[phase]:
        keys = list(meta["query_sha256"])
        if phase == "extraTime":
            if left in v2.SUPPORT:
                keys = list(ext.SUPPORT_KEYS)
            elif left in v2.CLOSED:
                keys = list(ext.CLOSED_KEYS)
        output[f"{left}/{right}"] = ext.pair(groups, left, right, meta["mode"], meta["diagnostics"], keys)
    return output


def synchronized(reports):
    differences = {}
    for phase in ("costs", "labels", "bridge"):
        match = [reports[t]["arms"] for t, pair in v3.TAGS.items() if t in reports and pair[0] == phase]
        if len(match) != 2:
            continue
        for arm in match[0]:
            left, right = (x[arm]["normalized"] for x in match)
            changed = [k for k in left if not same(left[k], right[k])]
            if changed:
                differences[f"{phase}/{arm}"] = changed
    return differences


def summarize(run, validated, observer, refs, issues):
    meta, groups, _ = validated
    phase, _, label, mode = run["tag"].split("-")
    oracle = pinned(cohort.PREFIXES, cohort.PREFIXES_HASH)["policies"] if phase == "costs" else {}
    sizes = {k: v[0] for k, v in refs.items()}
    stats = cohort.evaluate(run, observer, refs, oracle, issues, refs.copy(), sizes, validated, v3.SOURCES[label])
    stats["exposure"] = ext.exposure.job(run, validated)
    stats["pairs"] = comparisons(meta, groups, phase)
    ext.exposure.completion_bounds(stats, meta, groups)
    if meta["diagnostics"]:
        for arm, rows in groups.items():
            normalized = {r["id"]: dict(status=r["status"], **ext.normalized(r, CHANNELS)) for r in rows}
            stats["arms"][arm]["normalized"] = normalized
        if phase == "costs":
            stats["pricing"] = costs.compare(groups, observer)
    else:
        # The priced protocol has no main worker in its schedule. All
        # six policies execute in the same candidate release.
        control = "meeting" if phase == "pricedTime" else "main"
        stats["timing"] = dict(control=control, **cohort.timed(groups, mode, list(meta["query_sha256"]), control))
    return stats


def prior(folder, runs, observer, refs):
    windows = [r["utc_seconds"] for r in runs.values()]
    boots, hashes, last_trial = set(), {}, 0
    for tag, run in runs.items():
        if tag.startswith("full-"):
            for worker in run["evidence"]["modes"].values():
                for key, outcome in worker["outcomes"].items():
                    if key in refs and isinstance(outcome, list):
                        require(same(outcome, refs[key]), "earlier full answer drift")
    for directory, tags in (("cohorts", panel.TAGS), ("worker-age", panel.AGE_TAGS), ("extensions", v2.TAGS)):
        for path in sorted((folder / directory).glob("*.json.gz")):
            tag = path.name.removesuffix(".json.gz")
            require(tag in tags, "unknown earlier cohort")
            run, hashes[tag] = ext.read_run(path, tag)
            panel.validate(run, tag, observer)
            windows.append(run["utc_seconds"])
            boots.add(run["trial_boot_sha256"])
            last_trial = max(last_trial, run["utc_seconds"]["complete"])
    require(len(boots) == 1, "missing or inconsistent earlier subgroup boot")
    return windows, boots.pop(), hashes, last_trial


def report(folder):
    runs, receipts = ext.controls(folder)
    latest_gate = ext.verify_gates(runs)
    observer = runs[corpus.OBSERVER]
    refs = v3.inputs(observer)["checked-v2.json"]["answers"]
    windows, boot, earlier, last_trial = prior(folder, runs, observer, refs)
    hashes, issues, reports, seen = {}, defaultdict(list), {}, set()
    panels = defaultdict(dict)
    for path in sorted((folder / "v3").glob("*.json.gz")):
        tag = path.name.removesuffix(".json.gz")
        require(tag in v3.WD2, "unexpected WD2 campaign")
        run, hashes[tag] = ext.read_run(path, tag)
        validated = pack.validate(run, tag, observer)
        phase, mode = v3.TAGS[tag]
        panels[phase][mode] = validated[1]
        fingerprint = digest(run["files"]["samples.jsonl"].encode())
        require(run["trial_boot_sha256"] == boot and fingerprint not in seen, "changed boot or reused samples")
        require(run["utc_seconds"]["started"] >= max(observer["utc_seconds"]["complete"], latest_gate, last_trial),
                "late selection or producer gate")
        seen.add(fingerprint)
        windows.append(run["utc_seconds"])
        reports[tag] = summarize(run, validated, observer, refs, issues)
    require(reports, "no v3 receipts")
    windows.sort(key=lambda x: x["started"])
    require(all(a["complete"] <= b["started"] for a, b in zip(windows, windows[1:])), "overlapping jobs")
    ordered = sorted(reports, key=lambda k: reports[k]["utc_seconds"]["started"])
    require(ordered == [k for k in v3.WD2 if k in reports], "changed v3 job order")
    return dict(format="crj-v3-report", machine="wd2", plan_sha256=digest(encoded(plan(observer))),
                observer_sha256=receipts[corpus.OBSERVER], producer_gates_sha256={k: receipts[k] for k in ext.GATES},
                earlier_cohorts_sha256=earlier, packs_sha256=hashes,
                campaigns=reports, issues=issues, work_differences=synchronized(reports),
                interfaces=ext.exposure.matched_interfaces(panels),
                pending=[tag for tag in v3.WD2 if tag not in reports], assigned_elsewhere=list(v3.WD1))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--verify", type=Path)
    p.add_argument("--complete", action="store_true")
    stage = p.add_mutually_exclusive_group()
    stage.add_argument("--plan", action="store_true")
    stage.add_argument("--write-inputs", type=Path)
    args = p.parse_args()
    if args.plan or args.write_inputs:
        require(not args.complete, "cannot check completion from a plan")
        runs, _ = corpus.load(args.folder)
        corpus.schedule(runs)
        observer = runs[corpus.OBSERVER]
        if args.write_inputs:
            require(not args.verify, "input reconstruction is separate")
            args.write_inputs.mkdir()
            for name, data in v3.inputs(observer).items():
                (args.write_inputs / name).write_bytes(encoded(data))
            return
        result = plan(observer)
    else:
        result = report(args.folder)
        if args.complete:
            require(result["earlier_cohorts_sha256"].keys() ==
                    panel.TAGS.keys() | panel.AGE_TAGS.keys() | v2.TAGS.keys(),
                    "incomplete earlier WD2 cohort ledger")
    if args.verify:
        require(args.verify.read_bytes() == encoded(result), "v3 replay drift")
    else:
        sys.stdout.buffer.write(encoded(result))
    if result.get("issues") or (args.complete and result["pending"]):
        raise SystemExit("v3 validation incomplete, see report")


if __name__ == "__main__":
    main()
