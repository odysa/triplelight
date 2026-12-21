"""Replay the 832 row exclusions from public evidence plus the pinned query checkout, without HDT access."""

import argparse
import json
from pathlib import Path

from . import columns, costs, reference, report
from audit_pack import parse, require
from factor_diagnostic import encoded
from factor_hdt_capture import choose, register
from prepare import digest


def merge(groups, prior, lower, bounds):
    """A whole registered tier can transfer a threshold only if every member certifies it."""
    require(bounds["row_limit"] == costs.ROWS, "threshold changed")
    require(set(groups) == set(bounds["groups"]), "different tier names")
    seen, additional = set(), set()
    for name, keys in groups.items():
        require(not seen.intersection(keys) and len(set(keys)) == len(keys), "repeated question")
        seen.update(keys)
        observed = bounds["groups"][name]["observations"]
        require(len(keys) == observed["checked"], "partial tier")
        if name in ("typed", "blank"):
            require(observed["exceeds_rows"] == 0 and all(prior[k].kind() == "exact"
                    and prior[k].exact <= costs.ROWS for k in keys), "changed controls")
        else:
            require(observed["exceeds_rows"] == len(keys), "missing threshold witness")
            require(all(prior[k].kind() in ("unknown", "threshold") for k in keys), "unexpected overlap")
            additional.update(keys)
    return lower | additional, dict(confirmed=len(additional), repeated=len(additional & lower),
                                    new=len(additional - lower))


def transfer(checkout, cases, prior, lower):
    """Certify the two oversized groups without importing any per-case HDT lengths."""
    selection = list(choose(checkout, reference.WAVE))
    plan = register(selection)
    release = parse(columns.SYNTAX.with_name("optional.json").read_bytes())
    raw = reference.SUMMARY.read_bytes()
    require(release["sources"]["optional_sha256"] == digest(raw), "different independent evidence")
    summary = parse(raw)
    require(summary["registration"] == digest(encoded(plan)), "different selection or evaluator")
    lookup = {c.query: c.key for c in cases if c.category == "opts"}
    groups = {role: [lookup[j.query] for j in selection if j.tier == role] for role in plan["tiers"]}
    require({k: len(v) for k, v in groups.items()} == plan["tiers"], "registration changed")
    return merge(groups, prior, lower, summary["bounds"])


def verify(checkout):
    cases, bags, batches, lower, _ = report.inputs(checkout)
    prior, _ = reference.reconcile([c.key for c in cases], batches, lower)
    merged, overlap = transfer(checkout, cases, prior, lower)
    release = parse(columns.SYNTAX.with_name("optional.json").read_bytes())
    widths = {k: costs.width(v) for k, v in columns.frozen(cases).items()}
    current, agreement = reference.reconcile(list(widths), batches, merged)
    require(not agreement["conflicts"], "public evidence conflicts")
    delivery = costs.exposures(widths, widths, current)
    comparison = costs.comparison(widths, current, set(batches["jena_blank"]) | set(batches["blank_526"]))
    require(comparison == release["comparison"], "comparison ceiling")
    for field in ("assigned", "delivery_excluded", "upper_bound"):
        require(delivery[field] == release["corpus"][field], "delivery ceiling")
    for name, family in release["families"].items():
        keys = [c.key for c in cases if c.category == name]
        floors = costs.exposures(keys, widths, current)
        require((floors["assigned"], floors["delivery_excluded"]) == (family["assigned"], family["delivery_excluded"]),
                "family totals")
    jobs = report.historical(widths, current, bags)
    require(jobs.keys() == release["logs"].keys(), "different archived runs")
    for name, run in jobs.items():
        original = release["logs"][name]
        for field in ("run", "by_stage", "controls"):
            require(original[field] == run[field], "job identity or clocks")
        require(run["by_status"].keys() == original["by_status"].keys(), "changed failure classes")
        for status, trial in run["by_status"].items():
            archived = original["by_status"][status]
            for field in ("assigned", "typed", "attempt_wall_ns"):
                require(trial[field] == archived[field], "status partition")
            require(trial["independent_floors"]["delivery"] == archived["independent_floors"].get("delivery", 0),
                    "status exposure")
    return dict(assigned=delivery["assigned"], thresholds=overlap, row_exclusions=delivery["delivery_excluded"],
                delivery_ceiling=delivery["upper_bound"], comparison_ceiling=comparison["upper_bound"], jobs=len(jobs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    print(json.dumps(verify(parser.parse_args().checkout), sort_keys=True))
