#!/usr/bin/env python3
"""Collect and independently replay exact seed bags and aggregate boundaries, offline."""
import argparse
from collections import Counter
from itertools import combinations
import json
import math
import os
from pathlib import Path
import re

from seed_capture import LAYOUTS, capture, digest, encode, image_pins, inputs, require, validate
from seed_probes import LIMIT, MAX, XSD, literal, probes


def parse(raw):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "duplicate JSON field")
        return obj
    return json.loads(raw, object_pairs_hook=unique)


def bag(rows):
    return Counter(encode(r) for r in rows)


def answer(raw, case):
    doc = parse(raw)
    names, rows = doc["head"]["vars"], doc["results"]["bindings"]
    require(isinstance(names, list) and sorted(names) == sorted(case.columns)
            and isinstance(rows, list), "invalid SELECT columns or rows")
    for row in rows:
        require(isinstance(row, dict) and row.keys() <= set(names), "unexpected binding")
        for cell in row.values():
            require(isinstance(cell, dict) and all(isinstance(v, str) for v in cell.values())
                    and ((cell.get("type") == "uri" and set(cell) == {"type", "value"})
                         or (cell.get("type") == "literal" and set(cell) == {"type", "value", "datatype"}
                             and cell["datatype"] in {XSD + "integer", XSD + "double"})),
                    "unexpected term")
            if cell["type"] == "literal":
                value = cell["value"]
                if cell["datatype"] == XSD + "integer":
                    require(re.fullmatch(r"[+-]?[0-9]+", value), "invalid integer")
                else:
                    require(re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?",
                                         value) and math.isfinite(float(value)), "invalid double")
    return rows


def classify(key, case, rows, baseline, is_control):
    if rows is None:
        return "incomplete"
    if case.kind == "unordered":
        return "inconclusive" if len(rows) == LIMIT and bag(rows) <= bag(case.rows) else "different"
    if case.kind != "baseline":
        return "match" if bag(rows) == bag(case.rows) else "different"
    # Baseline folds still have known counts, boundness and datatype constraints.
    if len(rows) != 1 or rows[0].get("n") != case.rows[0]["n"]:
        return "different"
    row = rows[0]
    if key.startswith("i-"):
        # Every shape includes multiple MAX values, so ordinary SUM must overflow.
        if "s" in row or ("d" in row and row["d"] != literal(MAX)):
            return "different"
    elif any(row.get(k, {}).get("datatype") != XSD + "double" for k in ("s", "d")):
        return "different"
    if is_control:
        return "control"
    if baseline is None:
        return "incomplete"
    return "same" if bag(rows) == bag(baseline) else "different"


def read_layout(folder, layout, record, cases):
    require(record["image"] == image_pins(folder / "image", layout), "changed image")
    require(record["wires"].keys() == cases.keys() == {p.stem for p in folder.glob("*.json")},
            "missing or extra answers")
    outputs = {}
    for key, case in cases.items():
        state, sha = record["wires"][key]
        raw = (folder / (key + ".json")).read_bytes()
        require(state in {"ok", "error", "timeout"} and sha == digest(raw), "wire or status drift")
        try:
            outputs[key] = answer(raw, case) if state == "ok" else None
        except (KeyError, TypeError, ValueError, RecursionError):
            outputs[key] = None
    return outputs


def compare(cases, left, right):
    changed, unavailable, inconclusive = [], [], []
    for key, case in cases.items():
        a, b = left[key], right[key]
        if a is None or b is None:
            unavailable.append(key)
        elif case.kind == "unordered" and all(
                classify(key, case, rows, None, False) == "inconclusive" for rows in (a, b)):
            inconclusive.append(key)
        elif bag(a) != bag(b):
            changed.append(key)
    return dict(different=changed, incomplete=unavailable, inconclusive=inconclusive,
                same=len(cases) - len(changed) - len(unavailable) - len(inconclusive))


def replay(root, cases):
    raw = (root / "receipt.json").read_bytes()
    receipt = parse(raw)
    require(receipt["inputs"] == inputs(root, cases), "changed registration")
    baseline = receipt["baseline"]
    require(baseline in receipt["arms"], "missing baseline")
    observed = {}
    for name, arm in receipt["arms"].items():
        validate(name, arm["revision"])
        require(re.fullmatch("[0-9a-f]{64}", arm["binary"]) and arm["layouts"].keys() == LAYOUTS.keys(),
                "invalid binary or layouts")
        for layout, record in arm["layouts"].items():
            observed[name, layout] = read_layout(root / "runs" / name / layout, layout, record, cases)
    control = observed[baseline, "legacy"]
    report = dict(receipt=digest(raw), baseline=baseline + "/legacy", runs={})
    verified = {k: control[k] for k, p in cases.items()
                if classify(k, p, control[k], None, True) == "control"}
    for (name, layout), results in observed.items():
        verdicts = {k: classify(k, p, results[k], verified.get(k), results is control)
                    for k, p in cases.items()}
        report["runs"][name + "/" + layout] = dict(counts=Counter(verdicts.values()), cases=verdicts)
    report["pairs"] = {"/".join(a) + "-vs-" + "/".join(b): compare(cases, observed[a], observed[b])
                       for a, b in combinations(observed, 2)}
    return report


def check(root, expected_sha, cases):
    raw = (root / "report.json").read_bytes()
    require(digest(raw) == expected_sha, "report pin mismatch")
    report = replay(root, cases)
    require(raw == encode(report), "report differs from replay")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--arm", nargs=3, action="append", metavar=("LABEL", "BINARY", "REVISION"))
    mode.add_argument("--check", metavar="REPORT_SHA256")
    parser.add_argument("--extend", nargs=2, metavar=("PRIOR_ROOT", "PRIOR_REPORT_SHA256"))
    args = parser.parse_args()
    os.umask(0o077)
    cases = probes()
    path = args.root / "report.json"
    prior = None
    if args.extend:
        require(args.arm, "--extend requires a new arm")
        source, sha = Path(args.extend[0]), args.extend[1]
        checked = check(source, sha, cases)
        previous = (source / "receipt.json").read_bytes()
        require(digest(previous) == checked["receipt"], "changed prior receipt")
        prior = source, parse(previous), sha
    if args.arm:
        capture(args.root, args.arm, cases, prior)
        report = replay(args.root, cases)
        path.write_bytes(encode(report))
    else:
        report = check(args.root, args.check, cases)
    print("report_sha256", digest(encode(report)))
    failed = False
    for name, run in report["runs"].items():
        print(name, json.dumps(run["counts"], sort_keys=True))
        failed |= any(run["counts"][k] for k in ("different", "incomplete"))
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
