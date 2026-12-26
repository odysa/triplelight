#!/usr/bin/env python3
"""Replay the terminal integer diagnostic against strict typed Jena bags, offline."""

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import fixture
from fixture import digest, parse, require
from folds import XSD, bindings, numeric

PIN = "0df4170170501a1151382076bbdc0a0915a2bcd0a8f9bdf977829ee87efdeacd"
DIVISION = {"negative-tie": -3, "tie-even": 1, "tie-odd": 3}
ARMS = ("default", "diagnostic")
DECISIONS = {"applied", *("fallback-" + key for key in
             ("shape", "options", "empty", "argument", "type", "range", "dataset"))}
FAILURES = {"timeout", "error", "invalid-decision"}
OUTCOMES = {(True, True): "kept", (True, False): "lost", (False, True): "gained", (False, False): "different"}


def signature(raw):
    doc = parse(raw)
    require(isinstance(doc, dict) and set(doc) == {"head", "results"}
            and set(doc["head"]) == {"vars"} and set(doc["results"]) == {"bindings"},
            "expected a SELECT result")
    parsed = bindings(raw)
    require(all(numeric(term) is not None for row in parsed["rows"] for term in row.values()),
            "expected numeric bindings")
    return parsed["typed"]


def division(name):
    # n / 2**25 = n * 5**25 / 10**25. An exact half at place 24 terminates.
    n = DIVISION[name]
    query = f"SELECT ({n} / 33554432 AS ?a) WHERE {{}}\n".encode()
    value = ("-" if n < 0 else "") + f"0.{abs(n) * 5**25:025d}"
    term = dict(type="literal", datatype=XSD + "decimal", value=value)
    doc = dict(head=dict(vars=["a"]), results=dict(bindings=[dict(a=term)]))
    return query, signature(json.dumps(doc))


def frozen():
    reg, matrix, prior = fixture.registered()
    raw = (HERE / "registration.json").read_bytes()
    require(digest(raw) == PIN, "changed wide registration")
    spec = parse(raw)
    require(spec["parent"]["registration_sha256"] == fixture.PIN
            and all(reg["jena"][k] == v for k, v in spec["jena"].items()), "changed parent")
    pins = (fixture.HERE / "classpath.sha256").read_text().splitlines()
    require(len(pins) == reg["jena"]["jars"]
            and digest(b"".join(bytes.fromhex(pin.split()[0]) for pin in pins))
            == reg["jena"]["ordered_jars_sha256"], "changed classpath inventory")
    for name, sha in spec["files"].items():
        require(digest((HERE / name).read_bytes()) == sha, f"changed {name}")
    extra = parse((HERE / "inputs.json").read_bytes())
    probes = sorted(extra.keys() - DIVISION.keys(), key=lambda k: k + ".rq")
    texts = matrix | {k: extra[k].encode() for k in [*probes, *DIVISION]}
    require(len(matrix) == 120 and len(probes) == 28 and len(texts) == 151, "incomplete inputs")
    parent = parse((fixture.HERE / "bodies.json").read_bytes())
    new = parse((HERE / "bodies.json").read_bytes())
    require(parent.keys().isdisjoint(new), "overlapping response IDs")
    bodies = parent | new
    for name, body in bodies.items():
        raw = body["text"].encode()
        require(name == digest(raw)[:12] and body["sha256"] == digest(raw)
                and signature(raw) == body["typed"], "changed body or signature")

    expected, pairs, seen = {}, {}, set()
    transcript = {"matrix": [], "probes": []}
    with (HERE / "cases.tsv").open() as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    require([r["case"] for r in rows] == list(texts), "incomplete or reordered inventory")
    for row in rows:
        k, ref, left, right, decision = (row[field] for field in
                                         ("case", "jena", *ARMS, "decision"))
        require(digest(texts[k]) == row["query_sha256"], f"changed query {k}")
        expected[k] = bodies[ref]["typed"]
        seen.add(ref)
        if k in DIVISION:
            require((left, right, decision) == ("-", "-", "division-only")
                    and (texts[k], expected[k]) == division(k), "invalid direct division control")
            continue
        if k in matrix:
            require(bodies[ref]["text"].encode() == prior["jena"][k]
                    and bodies[left]["text"].encode() == prior["main"][k], "changed parent replay")
        seen.update([left, right])
        a, b = bodies[left]["typed"], bodies[right]["typed"]
        require(decision in DECISIONS and (decision == "applied" or a == b), "invalid fallback")
        pairs[k] = a, b, decision
        transcript["matrix" if k in matrix else "probes"].append(dict(
            name=k, status=decision, same=a == b, default_jena=a == expected[k],
            diagnostic_jena=b == expected[k]))
    raw = (json.dumps(transcript, sort_keys=True, indent=2) + "\n").encode()
    require(new.keys() <= seen and digest(raw) == spec["origin"]["comparison_sha256"],
            "unused body or changed comparison transcript")
    return spec, texts, expected, pairs


def compare(expected, frozen_pairs, pairs):
    require(pairs.keys() == frozen_pairs.keys(), "incomplete paired inventory")
    totals = {label: Counter() for label in ("integer", "double", "extra")}
    details = {}
    for key, (default, wide, decision) in pairs.items():
        group = "integer" if key.startswith("i-") else "double" if key.startswith("d-") else "extra"
        counts = totals[group]
        counts["cases"] += 1
        counts["changed"] += pairs[key] != frozen_pairs[key]
        counts["applied"] += decision == "applied"
        a, b = default == expected[key], wide == expected[key] and decision in DECISIONS
        counts["default_match"] += a
        counts["wide_match"] += b
        if default is None or wide is None or decision not in DECISIONS:
            outcome = "incomplete"
        else:
            counts["changed_fallback"] += decision != "applied" and default != wide
            outcome = OUTCOMES[a, b]
        counts[outcome] += 1
        details[key] = decision, outcome
    return totals, details


def check_jena(folder, texts, expected):
    fixture.check_inputs(folder.parent, texts)
    files = {p.stem: p for p in folder.glob("*.json")}
    require(files.keys() == expected.keys(), "incomplete Jena capture")
    for key, file in files.items():
        require(signature(file.read_bytes()) == expected[key], f"changed Jena answer {key}")


def check_capture(root, spec, texts, keys):
    fixture.check_inputs(root, texts)
    meta = parse((root / "receipt.json").read_bytes())
    require(set(meta) == {"registration", "binary_sha256", "revision", "image", "cases"}
            and meta["registration"] == PIN and re.fullmatch("[0-9a-f]{40}", meta["revision"])
            and re.fullmatch("[0-9a-f]{64}", meta["binary_sha256"])
            and meta["cases"].keys() == keys, "invalid capture receipt")
    require(meta["image"] == image_hashes(root, spec) == spec["engine"]["image_sha256"],
            "changed image")
    for arm in ARMS:
        require({p.stem for p in (root / arm).glob("*.json")} == keys, f"incomplete {arm}")
    pairs = {}
    for key, record in meta["cases"].items():
        require(record.keys() == set(ARMS), "missing arm")
        terms = []
        for arm in ARMS:
            status, sha = record[arm]
            valid = {"ok"} if arm == "default" else DECISIONS
            raw = (root / arm / (key + ".json")).read_bytes()
            require(status in valid | FAILURES and sha == digest(raw), f"changed {arm} {key}")
            try:
                terms.append(signature(raw) if status in valid else None)
            except (KeyError, TypeError, ValueError, RecursionError):
                terms.append(None)
        pairs[key] = *terms, record["diagnostic"][0]
    return pairs


def image_hashes(root, spec):
    files = {p.name: p for p in (root / "image").iterdir()}
    require(files.keys() == spec["engine"]["image_sha256"].keys(), "unexpected image members")
    return {name: digest(p.read_bytes()) for name, p in files.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-inputs", type=Path, help="create the 151 inputs in a new directory")
    parser.add_argument("--check", type=Path, help="check a paired rerun directory")
    parser.add_argument("--jena", type=Path, help="check 151 fresh Jena answers below the input directory")
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    spec, texts, expected, historical = frozen()
    if args.write_inputs:
        fixture.materialize(args.write_inputs, texts)
    if args.jena:
        check_jena(args.jena, texts, expected)
    pairs = check_capture(args.check, spec, texts, historical.keys()) if args.check else historical
    totals, details = compare(expected, historical, pairs)
    fields = ("cases", "applied", "default_match", "wide_match", "kept", "gained", "lost",
              "different", "incomplete", "changed_fallback", "changed")
    print("group", *fields, sep="\t")
    for name, counts in totals.items():
        print(name, *(counts[k] for k in fields), sep="\t")
    print("division-only", len(DIVISION), sep="\t")
    if args.details:
        print("case", "decision", "versus_jena", "replay", sep="\t")
        for key, detail in details.items():
            replay = "changed" if pairs[key] != historical[key] else "as-frozen"
            print(key, *detail, replay, sep="\t")
        for key in DIVISION:
            print(key, "division-only", "exact", "no-cli-pair", sep="\t")
    return int(any(c["changed"] or c["incomplete"] for c in totals.values()))


if __name__ == "__main__":
    raise SystemExit(main())
