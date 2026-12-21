#!/usr/bin/env python3
"""Audit directory comparisons without treating failed probes as completed answers."""

import argparse
from collections import Counter
import math
from pathlib import Path
import sys

from packed_report import summarize

sys.path.insert(0, str(Path(__file__).resolve().parent / "wdbench"))
from audit_pack import encoded, parse, require
from packed_compare import checked_outcomes, unpack, validate
from packed_dispatch import events
from packed_matrix import proof_value
from prepare import digest

METHODS = ("restart", "resume", "gallop")
# Ordered single-variable subset of the 184 proven pair cases.
SINGLE = "363cdaf7309ac908fac696886ae1ef9cda2ad5b1088c2817744b54044df7101b"
PROOF = "6daad40d10b8158c5af6e0561ca240b7abf041d34ccbd083d4119aac9acbc1c0"


def synthetic(doc):
    require(not summarize(doc, "off")["failed_attempts"], "failed synthetic trial")
    settings = {k: v for k, v in doc.items() if k not in
                ("timestamp", "attempts", "diagnostics")}
    settings["schedule"] = [(a["mode"], a["arm"], a["turn"]) for a in doc["attempts"]]
    keys = doc["query_sha256"]
    arms = {}
    for arm, lines in doc["diagnostics"].items():
        require(list(lines) == ["pools", *keys], "incomplete diagnostic pass")
        arms[arm] = {k: ("ok", events("\n".join(lines[k]).encode())) for k in keys}
    return settings, arms


def real(doc, reference):
    validate(doc)
    shapes = doc["shapes"]
    require(doc["cohort"] == "single" and digest(encoded(shapes)) == SINGLE, "unknown query roster")
    settings = {k: v for k, v in doc.items() if k not in
                ("samples_sha256", "receipt_sha256", "attempts")}
    arms = {}
    for arm, samples in doc["attempts"].items():
        rows = unpack(samples, shapes, arm.startswith("http."))
        actual = checked_outcomes(rows, shapes)
        for key, value in actual.items():
            if isinstance(value, list):
                require(value == proof_value(reference[key]), f"wrong answer {arm}/{key}")
        arms[arm] = {r["case"]: (r["status"], r["events"]) for r in rows}
    return settings, arms


def operations(record, method):
    calls = sum(record.get(name, 0) for name in (
        "filter.sweep", "filter.fence", "filter.carry", "filter.progressive",
        "multi.window", "multi.feedback", "multi.adaptive", "multi.carry", "multi.progressive"))
    work = {k: n for k, n in record.items() if k.startswith("directory.")}
    if not calls:
        require(not work, "unexpected directory events")
        return 0, 0, 0
    require(work.pop("directory." + method, 0) == calls, "missing directory trace")
    words, comparisons = work.pop("directory.words"), work.pop("directory.comparisons")
    require(not work and words <= comparisons and (words or not comparisons), "wrong search counters")
    if method == "gallop" and words:
        # Jensen bound over all participating targets, including those skipped.
        budget = 4 * words + 2 * words * math.log2(1 + record["frames.target"] / words)
        require(comparisons <= math.nextafter(budget, math.inf), "gallop bound exceeded")
    return calls, words, comparisons


def aligned(arms, prefix):
    keys = list(arms[0])
    require(all(list(a) == keys for a in arms), "different query order")
    paired, incomplete, changed = {}, {}, []
    for key in keys:
        statuses, traces = zip(*(a[key] for a in arms))
        if any(s != "ok" for s in statuses):
            incomplete[key] = statuses
            continue
        common = [{k: n for k, n in t.items() if not k.startswith(prefix)} for t in traces]
        if any(c != common[0] for c in common):
            changed.append(key)
        else:
            paired[key] = traces
    return paired, incomplete, changed


def analyze(arms):
    active, incomplete, changed = aligned(arms, "directory.")
    totals = Counter(completed=len(active) + len(changed))
    paired = {}
    for key, traces in active.items():
        work = [operations(t, m) for t, m in zip(traces, METHODS, strict=True)]
        if not work[0][0]:
            continue
        base = traces[0]
        row = Counter(calls=work[0][0], blocks=base.get("frames.target", 0),
                      visits=base.get("frames.visits", 0), replays=base.get("frames.replays", 0))
        require(work[1][1] == work[2][1] <= work[0][1], "inconsistent exhausted suffixes")
        for method, (_, words, comparisons) in zip(METHODS, work):
            row[method + "_words"] = words
            row[method + "_comparisons"] = comparisons
            if method != "restart":
                change = "more" if comparisons > work[0][2] else "same" if comparisons == work[0][2] else "fewer"
                totals[method + "_" + change] += 1
        totals.update(row)
        paired[key] = row
    return dict(totals=totals, by_query=paired, incomplete=incomplete, changed_dispatch=changed)


def replay(trials, reference=None, *, factor="search", methods=METHODS, measure=analyze):
    settings, arms = [], []
    for trial, method in zip(trials, methods, strict=True):
        config, outcomes = real(trial, reference) if reference is not None else synthetic(trial)
        require(config.pop(factor) == method, f"wrong {factor} order")
        require(not settings or (settings[0] == config and list(arms[0]) == list(outcomes)),
                "unmatched settings or arms")
        settings.append(config)
        arms.append(outcomes)
    result = {arm: measure([a[arm] for a in arms]) for arm in arms[0]}
    issues = [arm for arm, data in result.items() if data["changed_dispatch"] or
              any(len(set(s)) != 1 for s in data["incomplete"].values())]
    if not any(data["by_query"] for data in result.values()):
        issues.append("no paired activations")
    return dict(methods=methods, arms=result, issues=issues)


def main(description, *, factor="search", methods=METHODS, measure=analyze):
    parser = argparse.ArgumentParser(description=description)
    for name in (*methods, "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--reference", type=Path, help="for WDBench, the verified V5 reference.json")
    args = parser.parse_args()
    proof = None
    if args.reference:
        raw = args.reference.read_bytes()
        require(digest(raw) == PROOF, "unknown V5 proof")
        proof = parse(raw)["cases"]
    inputs = [getattr(args, method).read_bytes() for method in methods]
    report = replay([parse(raw) for raw in inputs], proof, factor=factor, methods=methods, measure=measure)
    report.update(input_sha256=list(map(digest, inputs)), reference_sha256=PROOF if proof else None)
    with args.output.open("xb") as out:
        out.write(encoded(report))
    if report["issues"]:
        raise SystemExit("unmatched controls or no paired activations")


if __name__ == "__main__":
    main(__doc__)
