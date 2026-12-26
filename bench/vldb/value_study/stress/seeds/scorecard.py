#!/usr/bin/env python3
"""Extend V8/V9 with legacy main and V9a, then optionally add V10 to a fresh directory."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re

import seed_capture as cap
import seed_check as checker
from seed_capture import digest, encode, require
from seed_probes import probes

PARENT = "e4db37d47572997b085d9ea2582fc901483bdcfc1699fd003844508e2e073bf2"
INPUTS = "f2fd53c8efd9a70e82bd361a972159509d2e52aaf3fe1a5b3fa873e27d78e1ea"
MAIN = ("e7110ab72614d89283e0318f4a3519232be670b6",
        "6748a0615fdad05463b64979fdbe49e257e9c8dabcf9ca3c03609e402e561a7c")
BASE = "main/legacy"
STAGES = ("V8/source", "V9/source", "V9a/source")
EDGES = ([(BASE, stage) for stage in STAGES] + [(STAGES[0], STAGES[1]), (STAGES[1], STAGES[2]),
         (STAGES[0], STAGES[2])] + [(BASE, v + "/legacy") for v in ("V8", "V9", "V9a")])


FOLLOWUP = [(arm, "V10/source") for arm in (BASE, *STAGES)] + [(BASE, "V10/legacy")]


def validate(record):
    require(record["inputs"] == INPUTS and record["inherited_report"] == PARENT
            and record["baseline"] == "V8" and record["legacy_only"] == ["main"]
            and record["checker"] == cap.pin(Path(__file__)), "wrong suite or parent")
    labels = {"main", "V8", "V9", "V9a"}
    if "previous_report" in record:
        labels.add("V10")
        require(re.fullmatch("[0-9a-f]{64}", record["previous_report"]), "invalid previous pin")
    require(record["arms"].keys() == labels, "wrong arm inventory")
    for name, arm in record["arms"].items():
        cap.validate(name, arm["revision"])
        expected = {"legacy"} if name == "main" else set(cap.LAYOUTS)
        require(arm["layouts"].keys() == expected and re.fullmatch("[0-9a-f]{64}", arm["binary"]),
                "invalid layouts or executable")
        if name == "main":
            require((arm["revision"], arm["binary"]) == MAIN, "wrong main build")


def extend(root, prior, arms, legacy_only, cases):
    source, sha = Path(prior[0]), prior[1]
    if sha == PARENT:
        require(legacy_only == ["main"] and len(arms) == 2 and {a[0] for a in arms} == {"main", "V9a"},
                "need pinned prior, main and V9a")
        checked = checker.check(source, sha, cases)
    else:
        require([a[0] for a in arms] == ["V10"] and not legacy_only,
                "second extension takes one V10 arm")
        checked = check(source, sha, cases)
        legacy_only = ["main"]
    prior_raw = (source / "receipt.json").read_bytes()
    require(digest(prior_raw) == checked["receipt"], "prior receipt changed")
    previous = checker.parse(prior_raw)
    require("V10" not in previous["arms"], "already extended")
    binaries = {}
    for label, path, revision in arms:
        cap.validate(label, revision)
        binary = Path(path).resolve(strict=True)
        fingerprint = cap.pin(binary)
        if label == "main":
            require((revision, fingerprint) == MAIN, "wrong main build")
        binaries[label] = binary, revision, fingerprint
    root.mkdir()
    receipt = dict(inputs=cap.inputs(root, cases, True), checker=cap.pin(Path(__file__)),
                   legacy_only=legacy_only)
    cap.inherit(root, source, receipt, previous, PARENT)
    if sha != PARENT:
        receipt["previous_report"] = sha
    for label, (binary, revision, before) in binaries.items():
        layouts = ["legacy"] if label in legacy_only else cap.LAYOUTS
        results = {layout: cap.collect(root, root / "runs" / label / layout, binary, layout, cases)
                   for layout in layouts}
        require(before == cap.pin(binary), "binary changed during capture")
        receipt["arms"][label] = dict(revision=revision, binary=before, layouts=results)
    validate(receipt)
    (root / "receipt.json").write_bytes(encode(receipt))


def transition(left, right):
    a, b = left["verdict"], right["verdict"]
    if "incomplete" in (a, b):
        return "incomplete"
    if "inconclusive" in (a, b):
        return "inconclusive"
    if a == "different":
        if b != "different":
            return "recovered"
        return "unchanged_defect" if left["bag"] == right["bag"] else "changed_defect"
    return "new" if b == "different" else "retained"


def signature(rows):
    if rows is None:
        return None
    return digest(b"".join(sorted(map(encode, rows))))


def score(cases, observations, receipt_sha):
    control = observations[BASE]
    report = dict(schema="fold-seed-scorecard-v1", baseline=BASE, receipt=receipt_sha,
                  runs={}, transitions={})
    verified = {k: control[k] for k, p in cases.items()
                if checker.classify(k, p, control[k], None, True) == "control"}
    for name, outputs in observations.items():
        require(outputs.keys() == cases.keys(), "case inventory changed")
        results = {}
        for key, case in cases.items():
            rows = outputs[key]
            verdict = checker.classify(key, case, rows, verified.get(key), name == BASE)
            results[key] = dict(kind=case.kind, verdict=verdict, bag=signature(rows))
        report["runs"][name] = dict(cases=results, counts=Counter(x["verdict"] for x in results.values()))
    edges = EDGES + FOLLOWUP if "V10/source" in observations else EDGES
    for a, b in edges:
        left, right = [report["runs"][name]["cases"] for name in (a, b)]
        changes = {k: transition(left[k], right[k]) for k in cases}
        report["transitions"][a + " -> " + b] = dict(cases=changes, counts=Counter(changes.values()))
    return report


def pinned_score(cases, observations, raw):
    # Reconstruct the original receipt and its complete score, including negative results.
    # The extra arm cannot silently replace any earlier result, identity or baseline.
    record = checker.parse(raw)
    if "previous_report" in record:
        previous_pin = record.pop("previous_report")
        del record["arms"]["V10"]
        validate(record)
        earlier = {k: v for k, v in observations.items() if not k.startswith("V10/")}
        original = score(cases, earlier, digest(encode(record)))
        require(digest(encode(original)) == previous_pin, "prior score changed")
    return score(cases, observations, digest(raw))


def replay(root, cases):
    raw = (root / "receipt.json").read_bytes()
    receipt = checker.parse(raw)
    validate(receipt)
    require(cap.inputs(root, cases) == INPUTS, "unexpected registration")
    observations = {name + "/" + layout: checker.read_layout(
        root / "runs" / name / layout, layout, record, cases)
        for name, arm in receipt["arms"].items() for layout, record in arm["layouts"].items()}
    return pinned_score(cases, observations, raw)


def check(root, pin, cases):
    raw = (root / "report.json").read_bytes()
    require(digest(raw) == pin, "wrong report pin")
    report = replay(root, cases)
    require(encode(report) == raw, "report differs from replay")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--extend", nargs=2, metavar=("PRIOR", "REPORT_SHA256"))
    mode.add_argument("--check", metavar="REPORT_SHA256")
    parser.add_argument("--arm", nargs=3, action="append", metavar=("LABEL", "BINARY", "REVISION"))
    parser.add_argument("--legacy-only", action="append")
    args = parser.parse_args()
    os.umask(0o077)
    cases = probes()
    if args.extend:
        extend(args.root, args.extend, args.arm or [], args.legacy_only, cases)
        report = replay(args.root, cases)
        (args.root / "report.json").write_bytes(encode(report))
    else:
        require(not args.arm and not args.legacy_only, "cannot collect in check mode")
        report = check(args.root, args.check, cases)
    print("report_sha256", digest(encode(report)))
    failed = False
    for group in ("runs", "transitions"):
        for name, detail in report[group].items():
            counts = detail["counts"]
            print(name, json.dumps(counts, sort_keys=True))
            failed |= bool(counts["different"] or counts["incomplete"])
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
