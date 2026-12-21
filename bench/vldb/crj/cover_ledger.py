#!/usr/bin/env python3
"""Rebuild the native matching and cover diagnostics without graph IDs."""
import argparse
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_trials import inspect
from oracle.cover import root_cover
from replay_campaign import check_fixture, check_logs, fixture, generate, unpack
from trials import checksum, require

ARMS = ("disabled", "forward", "reverse", "heuristic", "independent", "paired", "meeting",
        "cover", "cover-reverse", "matched")
PLANS = ARMS[-3:]
SPLITS = ("tiny", "train", "held", "tradeoff")
CELLS = [(name, 32) for name in SPLITS] + [("held", 1), ("tradeoff", 1)]


def roles(request):
    """Use the independent prefix-cut solver on unit role capacities."""
    active = {(s, t) for s, t in request.pairs if request.known and (s != t or request.plus)}
    selected = {}
    for name in PLANS[:2]:
        left, right = root_cover(active, name == "cover-reverse")
        selected[name] = sum(left.values()), sum(right.values())
    selected["matched"] = len({s for s, _ in active}), len({t for _, t in active})
    require(sum(selected["cover"]) == sum(selected["cover-reverse"]), "dual cover cost drift")
    return selected, len(active)


def check_selection(batch, case, plan):
    """Check each completed batch independently of its elapsed time."""
    selected, active = plan
    arm = batch["strategy"]
    for field in ("matched_pairs", "matching_probes", "matching_passes", "matching_ns",
                  "opened_forward", "opened_reverse", "scheduler_ns", "peak_bytes"):
        require(type(batch.get(field)) is int and batch[field] >= 0, "invalid " + field)
    require(all(batch[k] == case[k] for k in ("rows", "sources", "targets", "pairs", "plus", "inverse",
                                               "predicate_known")), "demand drift")
    require(batch["matched_pairs"] == sum(selected["cover"]), "matching is not maximum")
    opened = batch["opened_forward"], batch["opened_reverse"]
    require(opened == selected[arm], "wrong opened role counts")
    require(1 <= batch["matching_passes"] <= batch["matched_pairs"] + 1
            and active <= batch["matching_probes"] <= 2 * batch["matching_passes"] * active,
            "invalid matching work")
    require(batch["matching_ns"] <= batch["scheduler_ns"], "matching clock outside scheduler")
    require(batch["input_bytes"] + batch["scratch_bytes"] == batch["peak_bytes"], "invalid charge")


def matching(batch, case, plan):
    check_selection(batch, case, plan)
    turns = 2 if batch["strategy"] == "matched" else 1
    require(batch["events"] == batch["seeks"] == batch["rounds"] * turns
            and batch["edges"] <= batch["events"], "invalid cursor accounting")


def audit(rows, meta, plans):
    cases = {c["id"]: c for c in meta["cases"]}
    decisions = {}
    aggregate = {}
    identity = []
    for arm, samples in rows.items():
        complete = {}
        totals, states = Counter(), Counter()
        for sample in samples:
            name, batches = sample["id"], sample["batches"]
            require(len(batches) <= 1, "multiple dispatch records")
            identity.append([arm, name, sample["status"], sample.get("typed"),
                             [{k: v for k, v in b.items() if not k.endswith("_ns")} for b in batches]])
            if sample["status"] != "ok":
                states[sample["status"]] += 1
                continue
            if arm == "disabled":
                require(not batches, "baseline attempted a speculative traversal")
                states["disabled"] += 1
                continue
            require(len(batches) == 1 and batches[0]["strategy"] == arm, "wrong policy")
            batch = batches[0]
            states[batch["reason"]] += 1
            if not cases[name]["eligible"]:
                require(batch["reason"] in ("same", "fixed"), "unsupported case executed")
                continue
            if batch["fallback"]:
                require(batch["reason"] == "capacity", "unexpected refusal")
                continue
            require(batch["eligible"] and batch["reason"] == "eligible", "missing dispatch")
            if arm in PLANS:
                matching(batch, cases[name], plans[name])
            if cases[name]["family"] == "dense" and arm in (*PLANS[:2], "meeting"):
                n = cases[name]["n"]
                expected = 2 * n + 4 if arm == "meeting" else n ** 3
                require(batch["events"] == expected, "dense separation changed")
            complete[name] = batch["events"]
            totals.update({k: batch[k] for k in ("events", "edges", "rounds", "matched_pairs",
                                                  "matching_probes", "matching_passes") if k in batch})
            totals["max_peak_bytes"] = max(totals["max_peak_bytes"], batch["peak_bytes"])
        aggregate[arm] = dict(states=states, completed=totals)
        decisions[arm] = complete
    meeting = decisions["meeting"]
    for arm in PLANS:
        paired = {name: events - meeting[name] for name, events in decisions[arm].items() if name in meeting}
        signed = Counter("more" if delta > 0 else "less" if delta < 0 else "equal" for delta in paired.values())
        aggregate[arm]["events_vs_meeting"] = dict(counts=signed, changes={n: d for n, d in paired.items() if d})
    return aggregate, identity


def check(root, work):
    source = json.loads((root / "workers.json").read_bytes())
    require(source["revision"] == "c666b093f939c874e356fdfaa3f3d461a6c33818", "worker revision")
    result = {"workers": source, "cells": {}, "attempts": 0, "typed": 0}
    inputs = {}
    for split in SPLITS:
        folder = work / split
        meta = fixture(folder, {"split": split})
        build = generate.tradeoff if split == "tradeoff" else generate.families
        graph = generate.Graph()
        plans = {f"{case.family}-{n}": roles(case) for n in meta["sizes"] for case in build(graph, n)}
        inputs[split] = meta, checksum(folder / "manifest.json"), plans
    for split, cap in CELLS:
        meta, digest, plans = inputs[split]
        cell = f"{split}-{cap}"
        reference = None
        for mode in ("ids", "http"):
            location = f"{mode}-{cell}"
            target = work / location
            unpack(root / location, target)
            manifest, rows = inspect(target)
            require(tuple(rows) == ARMS and manifest["diagnostics"] and manifest["mode"] == mode
                    and manifest["memory_mib"] == cap and manifest["cache_mib"] == 32
                    and manifest["threads"] == 1 and manifest["timeout_s"] == 12,
                    "unmatched controls")
            require(manifest["binaries"]["release"] == source[mode], "binary drift")
            check_fixture(manifest, rows, meta, digest)
            check_logs(target, rows)
            metrics, identities = audit(rows, meta, plans)
            pair = manifest["store"], identities
            if reference is None:
                reference = pair
                result["cells"][cell] = metrics
            require(pair == reference, "HTTP and embedded physical work disagree")
            result["attempts"] += len(identities)
            result["typed"] += sum(r[2] == "ok" for r in identities)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        print(json.dumps(check(args.root, Path(folder)), sort_keys=True, indent=2))
