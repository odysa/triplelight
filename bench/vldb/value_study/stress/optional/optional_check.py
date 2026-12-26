#!/usr/bin/env python3
"""Create OPTIONAL inputs or compare local answer directories. This checker runs no engine."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from probes import cases, fixture, source
from fixture import digest, parse, require
from folds import XSD, bindings, numeric


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def answer_term(term):
    if term["type"] == "uri":
        return set(term) == {"type", "value"}
    if term.get("datatype") == XSD + "int":
        # Keep the derived datatype in the strict signature.
        text = term["value"]
        return (term["type"] == "literal" and set(term) == {"type", "datatype", "value"}
                and len(text) <= 1024 and re.fullmatch(r"[+-]?[0-9]+", text)
                and -(1 << 31) <= int(text) < (1 << 31))
    return numeric(term) is not None


def signature(raw, blank_key):
    """One blank key per row. Preserve its entire class, including duplicate rows and equal classes."""
    doc = parse(raw)
    require(isinstance(doc, dict) and set(doc) == {"head", "results"}
            and set(doc["head"]) == {"vars"} and set(doc["results"]) == {"bindings"},
            "expected a SELECT result")
    parsed = bindings(raw)
    classes = defaultdict(list)
    for row in parsed["rows"]:
        for col, term in row.items():
            if blank_key and col == "k":
                require(set(term) == {"type", "value"} and term["type"] == "bnode" and term["value"],
                        "invalid blank key")
            else:
                require(answer_term(term), "unexpected answer term")
        if blank_key:
            require("k" in row, "blank key missing")
            classes[row["k"]["value"]].append(encode({k: v for k, v in row.items() if k != "k"}))
    if not blank_key:
        return parsed["typed"]
    # Tied classes are interchangeable. Giving each a separate rank preserves their number.
    order = sorted(classes, key=lambda key: sorted(classes[key]))
    labels = {key: str(i) for i, key in enumerate(order)}
    for row in parsed["rows"]:
        key = row["k"]
        key["value"] = labels[key["value"]]
    return fixture.canonical(encode(dict(head=dict(vars=parsed["names"]),
                                         results=dict(bindings=parsed["rows"]))), False)


def expected(case):
    doc = dict(head=dict(vars=case.variables), results=dict(bindings=case.rows))
    return signature(encode(doc), case.blank)


def manifest(probes):
    return dict(schema="optional-aggregate-20-v1", parent=fixture.PIN, graph_sha256=digest(source()),
                cases={k: dict(query_sha256=digest(c.query), expected=expected(c), kind=c.kind,
                               blank_key=c.blank) for k, c in probes.items()})


def materialize(folder, probes):
    folder.mkdir()
    (folder / "source.nt").write_bytes(source())
    (folder / "inputs.json").write_bytes(encode(manifest(probes)))
    for k, case in probes.items():
        (folder / (k + ".rq")).write_bytes(case.query)


def check_inputs(folder, probes):
    require((folder / "inputs.json").read_bytes() == encode(manifest(probes))
            and (folder / "source.nt").read_bytes() == source()
            and {p.stem: p.read_bytes() for p in folder.glob("*.rq")} == {k: c.query for k, c in probes.items()},
            "changed graph, queries or manifest")


def observe(folder, probes):
    check_inputs(folder.parent, probes)
    raw = {p.stem: p.read_bytes() for p in folder.glob("*.json")}
    require(folder.is_dir() and raw.keys() <= probes.keys(), "unexpected file or missing answer directory")
    receipt = folder / "collection.receipt"
    return replay(raw, probes, parse(receipt.read_bytes()) if receipt.exists() else None)


def replay(raw, probes, meta):
    if meta is None:
        states = {k: "ok" if k in raw else "missing" for k in probes}
    else:
        require(isinstance(meta, dict)
                and set(meta) == {"inputs_sha256", "binary_sha256", "revision", "layout", "states", "wires"}
                and meta["inputs_sha256"] == digest(encode(manifest(probes)))
                and meta["layout"] in ("legacy", "source")
                and re.fullmatch("[0-9a-f]{40}", meta["revision"])
                and re.fullmatch("[0-9a-f]{64}", meta["binary_sha256"])
                and meta["states"].keys() == raw.keys() == probes.keys()
                and set(meta["states"].values()) <= {"ok", "error", "timeout"}
                and meta["wires"] == {k: digest(v) for k, v in raw.items()}, "inconsistent capture")
        states = meta["states"]
    answers = {}
    for k, case in probes.items():
        status, typed = states[k], None
        if status == "ok":
            try:
                typed = signature(raw[k], case.blank)
            except (KeyError, TypeError, ValueError, RecursionError):
                status = "invalid"
        verdict = "incomplete" if typed is None else "match" if typed == expected(case) else "different"
        answers[k] = dict(status=status, wire_sha256=digest(raw[k]) if k in raw else None,
                          typed=typed, strict=verdict)
    return dict(receipt=meta, answers=answers)


def transition(left, right):
    if "incomplete" in (left["strict"], right["strict"]):
        return "incomplete"
    if left["typed"] == right["typed"]:
        return "same"
    if left["strict"] == "match":
        return "lost"
    return "gained" if right["strict"] == "match" else "both-different"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-inputs", type=Path, help="create a new input directory")
    parser.add_argument("--arm", action="append", default=[], nargs=2, metavar=("NAME", "FOLDER"))
    parser.add_argument("--save", type=Path, help="new portable JSON file of signatures and outcomes")
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    probes = cases()
    if args.write_inputs:
        materialize(args.write_inputs, probes)
    if not args.arm:
        require(args.save is None, "supply answers before saving")
        print("inputs", len(probes), digest(encode(manifest(probes))))
        return 0
    arms, comparisons = {}, {}
    first = args.arm[0][0]
    failed = False
    for name, folder in args.arm:
        require(re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,47}", name) and name not in arms, "invalid arm")
        arms[name] = item = observe(Path(folder), probes)
        if item["receipt"] is None:
            print(name, "unattested raw files")
        outcomes = item["answers"]
        for kind in sorted({c.kind for c in probes.values()}):
            counts = Counter(outcomes[k]["strict"] for k, c in probes.items() if c.kind == kind)
            print(name, kind, *(f"{label}={counts[label]}" for label in ("match", "different", "incomplete")))
            failed |= bool(counts["different"] or counts["incomplete"])
        if name != first:
            delta = {k: transition(arms[first]["answers"][k], outcomes[k]) for k in probes}
            comparisons[name] = delta
            print(first, "to", name, dict(Counter(delta.values())))
        if args.details:
            for k, result in outcomes.items():
                print(name, k, result["status"], result["strict"], comparisons.get(name, {}).get(k, "-"))
    if args.save:
        report = dict(inputs=manifest(probes), arms=arms, first=first, comparisons=comparisons)
        with args.save.open("xb") as stream:
            stream.write(encode(report))
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
