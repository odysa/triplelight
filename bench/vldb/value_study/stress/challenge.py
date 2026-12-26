#!/usr/bin/env python3
"""Replay the 120 aggregate cases offline, optionally comparing further answer directories."""

import argparse
import base64
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
import re

import fixture
from fixture import ARMS, PIN, digest, parse, require
from folds import bindings, compare, describe, shape

STATES = {"ok", "timeout", "error", "missing", "blocked"}
FLAGS = ("unbound_changed", "datatype_changed", "lexical_changed", "result_order_only", "decimal_precision",
         "different_possible_folds", "checked_overflow_possible", "projection_or_rows")


def attach(folder, texts):
    """The containing directory must supply the exact source and SELECTs."""
    fixture.check_inputs(folder.parent, texts)
    files = {p.stem: p for p in folder.glob("*.json")}
    require(folder.is_dir() and files.keys() <= texts.keys(), "unknown answer directory or file")
    captured = folder / "collection.receipt"
    meta = parse(captured.read_bytes()) if captured.exists() else None
    raw = {k: path.read_bytes() for k, path in files.items()}
    return dict(metadata=meta, wires={k: digest(v) for k, v in raw.items()},
                bodies={digest(v): base64.b64encode(v).decode("ascii") for v in raw.values()})


def decode_candidate(item, texts):
    require(set(item) == {"metadata", "wires", "bodies"}, "unexpected candidate fields")
    meta, wires = item["metadata"], item["wires"]
    raw = {k: base64.b64decode(v, validate=True) for k, v in item["bodies"].items()}
    require(wires.keys() <= texts.keys() and set(wires.values()) == raw.keys()
            and all(k == digest(v) for k, v in raw.items()), "changed raw response")
    if meta is None:
        states = {k: "ok" if k in wires else "missing" for k in texts}
    else:
        require(set(meta) == {"registration", "binary_sha256", "revision", "layout", "states", "wires", "stage"}
                and meta["registration"] == PIN and meta["layout"] in ("legacy", "source")
                and re.fullmatch("[0-9a-f]{40}", meta["revision"])
                and re.fullmatch("[0-9a-f]{64}", meta["binary_sha256"])
                and meta["wires"] == wires, "unknown capture profile or changed bodies")
        states = meta["states"]
        require(states.keys() == texts.keys() and set(states.values()) <= STATES, "changed capture inventory")
        if meta["stage"] == "ready":
            require(wires.keys() == texts.keys() and set(states.values()) <= {"ok", "error", "timeout"},
                    "missing CLI response")
        else:
            require(meta["stage"] in ("build-disk_failed", "verify_failed") and not wires
                    and set(states.values()) == {"blocked"}, "unexplained blocked request")
    return {key: (status, raw.get(wires.get(key))) for key, status in states.items()}


def observe(status, raw, model):
    item = dict(status=status, wire_sha256=digest(raw) if raw is not None else None)
    if status != "ok":
        return item, None
    try:
        result = bindings(raw)
    except (ValueError, KeyError, TypeError, UnicodeError, RecursionError):
        return dict(item, status="invalid_body"), None
    item.update(typed=result["typed"], diagnostics=describe(result, model))
    return item, result


def total(rows):
    def tally(field):
        return dict(Counter(r[field] for r in rows))
    sensitivity = Counter({True: 0, False: 0, None: 0})
    sensitivity.update(r["signed_exact"] for r in rows)
    return dict(cases=len(rows), strict=tally("strict"), signed_exact=dict(match=sensitivity[True],
                different=sensitivity[False], unavailable=sensitivity[None]),
                flags={flag: sum(r.get(flag) is True for r in rows) for flag in FLAGS})


def overview(cases, models, arm):
    counts, scales, statuses = Counter(), Counter(), Counter()
    for case in cases.values():
        model, answer = models[case["model"]], case["outcomes"][arm]
        statuses[answer["status"]] += 1
        diag = answer.get("diagnostics", {})
        if "s" in diag.get("unbound", ()):
            counts["sum_unbound"] += 1
            if model["final_outside_i64"]:
                counts["unbound_final_outside_i64"] += 1
            elif "overflow" in model["possible_sums"]:
                counts["unbound_prefix_exposure"] += 1
        if "a" in diag.get("unbound", ()):
            counts["avg_unbound"] += 1
        if "scale" in diag.get("a", {}):
            scales[str(diag["a"]["scale"])] += 1
        if case["inner_descending"] and diag.get("sum_consistent_with_descending") is False:
            counts["ordered_inner_outside_descending_model"] += 1
    return dict(statuses=dict(statuses), observations=dict(counts), decimal_avg_scales=dict(scales))


def report(extra):
    _, texts, historical = fixture.registered()
    data = {a: {k: ("ok", raw) for k, raw in items.items()} for a, items in historical.items()}
    for label, pack in sorted(extra.items()):
        require(re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,47}", label)
                and "-vs-" not in label and label not in data, "invalid or repeated candidate label")
        data[label] = decode_candidate(pack, texts)
    models, cases = {}, {}
    comparisons = {f"{a}-vs-{b}": (a, b) for a, b in combinations(data, 2)}
    for key, query in texts.items():
        family, wrapper, _, model = shape(key)
        name = f"{family}-{model['values']}"
        models[name] = model
        outcomes, parsed = {}, {}
        for arm, answers in data.items():
            outcomes[arm], parsed[arm] = observe(*answers[key], model)
            require(arm not in ARMS or parsed[arm] is not None, "unreadable frozen answer")
        pairs = {pair: compare(parsed[a], parsed[b], model) for pair, (a, b) in comparisons.items()}
        cases[key] = dict(query_sha256=digest(query), model=name, inner_descending=wrapper == "ordered",
                          outcomes=outcomes, comparisons=pairs)
    summary = {}
    for pair in comparisons:
        rows = [case["comparisons"][pair] for case in cases.values()]
        ordered = [case["comparisons"][pair] for case in cases.values() if case["inner_descending"]]
        summary[pair] = dict(total(rows), ordered_inner=total(ordered))
    return dict(schema="aggregate-fold-report-v1", registration=PIN, candidates=extra,
                models=models, cases=cases, summary=summary,
                arms={arm: overview(cases, models, arm) for arm in data})


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def check_report(raw):
    saved = parse(raw)
    result = report(saved["candidates"])
    require(encode(result) == encode(saved), "changed case, outcome, model or summary")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-inputs", type=Path, help="new directory for source.nt and the 120 SELECTs")
    parser.add_argument("--original", type=Path, help="verify all four raw baseline directories and oracle.log")
    parser.add_argument("--classpath", type=Path, help="verify Jena source, POM, 86 JARs and their order")
    parser.add_argument("--candidate", action="append", nargs=2, default=[], metavar=("LABEL", "DIRECTORY"))
    parser.add_argument("--save", type=Path, help="write a new portable JSON diagnostic with raw candidate bodies")
    parser.add_argument("--check", type=Path, help="replay a saved diagnostic without the candidate directory")
    args = parser.parse_args()
    if args.check and (args.candidate or args.save):
        parser.error("--check replays its own candidates")
    reg, texts, answers = fixture.registered()
    if args.classpath:
        fixture.check_java(args.classpath, reg["jena"])
    if args.original:
        fixture.verify_original(args.original, texts, answers, reg["jena"])
    if args.write_inputs:
        fixture.materialize(args.write_inputs, texts)
    require(len(dict(args.candidate)) == len(args.candidate), "repeated candidate label")
    result = (check_report(args.check.read_bytes()) if args.check else
              report({k: attach(Path(v), texts) for k, v in args.candidate}))
    if args.save:
        with args.save.open("xb") as out:
            out.write(encode(result))
    print("pair\trequests\tstrict_match\tstrict_different\tincomplete\tsigned_exact_match\t"
          "boundness_change\tdatatype_change\tdecimal_precision\tinner_order_different")
    for name, counts in result["summary"].items():
        strict, flags = counts["strict"], counts["flags"]
        print(name, counts["cases"], *(strict.get(k, 0) for k in ("match", "different", "incomplete")),
              counts["signed_exact"]["match"], flags["unbound_changed"], flags["datatype_changed"],
              flags["decimal_precision"], counts["ordered_inner"]["strict"].get("different", 0), sep="\t")


if __name__ == "__main__":
    main()
