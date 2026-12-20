#!/usr/bin/env python3
"""Bind path-site counts to complete WDBench attempts, retaining failures and non-dispatches."""
import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "wdbench"))
from audit_pack import DERIVED, FAILURES, encoded, fingerprint, pack, parse, require, uint, validate
from freeze import digest, emit

STATIC_SHA256 = "737100c1afa2a9c7948f046bf35e4066f266f70587db5ef9538e648885ffc0f1"
REASONS = {"eligible", "observe_capacity", "fixed", "same", "unsupported", "unbound", "invalid", "empty"}


def batch(record):
    reason = record["reason"]
    require(type(record["v"]) is int and record["v"] == 1 and record["strategy"] == "observe"
            and reason in REASONS, "wrong observer or reason")
    require(record["eligible"] is (reason in {"eligible", "observe_capacity"})
            and record["fallback"] is False and
            all(type(record[k]) is bool for k in ("plus", "inverse", "predicate_known")), "observer flags")
    require(all(type(record[k]) is int and record[k] == 0
                for k in ("events", "edges", "seeks", "rounds", "scheduler_ns")), "unexpected traversal")
    rows, a, b, n = (record[k] for k in ("rows", "sources", "targets", "pairs"))
    require(all(uint(v) for v in (rows, a, b, n)) and (rows == 0) == (reason == "empty"), "input counts")
    if reason == "eligible":
        require(0 < max(a, b) <= n <= min(rows, a * b), "impossible batch cardinalities")
    else:
        require(a == b == n == 0, "nonzero unknown counts")
    fields = ("rows", "reason", "eligible", "plus", "inverse", "predicate_known")
    return dict(**{k: record[k] for k in fields}, sources=a or None, targets=b or None, pairs=n or None,
                duplicate_factor=rows / n if n else None)


def read_batches(raw, keys):
    require(raw.endswith(b"\n"), "unterminated dispatch ledger")
    entries = [parse(line) for line in raw.splitlines()]
    require([e["id"] for e in entries] == list(keys), "missing, duplicate or reordered cases")
    require(all(type(e["batches"]) is list for e in entries), "invalid batch list")
    return {e["id"]: [batch(b) for b in e["batches"]] for e in entries}


def probe(path, keys):
    raw = path.read_bytes()
    entries = read_batches(raw, keys)
    outcomes = {}
    for line in raw.splitlines():
        r = parse(line)
        if r["status"] == "ok":
            require(fingerprint(r["typed"]) and uint(r["id_rows"]) and r["id_rows"] == r["typed"][0],
                    "invalid preliminary completion")
            outcomes[r["id"]] = r["typed"]
        else:
            require(r["status"] in FAILURES and "typed" not in r, "invalid preliminary failure")
            outcomes[r["id"]] = r["status"]
    return dict(suite="probe", mode="ids", inputs=dict(probe=digest(raw)), batches=entries, outcomes=outcomes)


def logs(folder):
    files = ("receipt.json", "samples.jsonl", "crj.jsonl")
    raw = {name: (folder / name).read_bytes() for name in files}
    hashes = {k: digest(v) for k, v in raw.items()}
    require(parse((folder / "crj-checksums.json").read_bytes()) == hashes, "missing or changed diagnostic files")
    meta = parse(raw["receipt.json"])
    require(meta.get("crj") == "observe" and meta.get("dispatch_log") is True, "wrong run policy")
    return meta, raw["crj.jsonl"], hashes


def campaign(folder, reference):
    meta, raw, hashes = logs(folder)
    data = pack(folder, reference if "reference_sha256" in meta else None)
    require(data["graph"] == DERIVED and list(data["modes"]) in (["ids"], ["http"]), "wrong graph or modes")
    for name in ("receipt.json", "samples.jsonl"):
        require(hashes[name] == data["inputs_sha256"][name], "measurement changed while reading")
    mode, worker = next(iter(data["modes"].items()))
    outcomes = worker["outcomes"]
    return dict(suite=data["suite"], mode=mode, inputs={**data["inputs_sha256"], **hashes},
                worker_sha256=worker["worker_sha256"], starts=worker["starts"], budgets=data["budgets"],
                batches=read_batches(raw, outcomes), outcomes=outcomes)


def status(answer):
    return "ok" if isinstance(answer, list) else answer


def active(run, key):
    return any(b["eligible"] for b in run["batches"][key])


def summarize(run, keys):
    reasons, coverage, transitions = Counter(), Counter(), Counter()
    counted = []
    for k in keys:
        batches = run["batches"][k]
        disposition = "eligible" if active(run, k) else "declined" if batches else "no_record"
        outcome = status(run["outcomes"][k])
        transitions[f"{disposition}/{outcome}"] += 1
        coverage[outcome] += 1
        reasons.update(b["reason"] for b in batches)
        counted.extend(b for b in batches if b["pairs"] is not None)
    return dict(queries=len(keys), statuses=dict(coverage), observed_by_status=dict(transitions),
                batch_reasons=dict(reasons), counted_rows=sum(b["rows"] for b in counted),
                sum_distinct_pairs=sum(b["pairs"] for b in counted))


def report(frozen, runs, prior):
    suite = runs[0]["suite"]
    keys = list(runs[0]["outcomes"])
    arms = {r["mode"]: r for r in runs}
    require(len(arms) == len(runs) and all(
        r["suite"] == suite and list(r["outcomes"]) == keys for r in runs), "different suites or repeated mode")
    selected = frozen["selection"]
    observed = [k for k in keys if any(active(run, k) for run in runs)]
    groups = {"all": keys, "frozen": [k for k in keys if k in selected],
              "candidate": [k for k in keys if selected.get(k) == "candidate"], "observed_union": observed}
    for family in ("paths", "c2rpqs"):
        groups[family] = [k for k in keys if k.startswith(family + "/")]
    summary = {mode: {g: summarize(run, ids) for g, ids in groups.items()} for mode, run in arms.items()}
    sources = {mode: r["outcomes"] for mode, r in arms.items()}
    for mode, answers in prior.items():
        sources["prior_" + mode] = {k: answers[k] for k in keys}
    comparisons = {}
    for a, b in combinations(sources, 2):
        changes, mismatches = Counter(), []
        for key in keys:
            x, y = sources[a][key], sources[b][key]
            changes[f"{status(x)}/{status(y)}"] += 1
            if isinstance(x, list) and isinstance(y, list) and x != y:
                mismatches.append(key)
        comparisons[f"{a}/{b}"] = dict(transitions=dict(changes), mismatch_ids=mismatches)
    return dict(format="crj-observation-v1", suite=suite, static_sha256=STATIC_SHA256,
                observed_union=observed, unexpected=[k for k in observed if selected.get(k) != "candidate"],
                candidates_without_eligible=[k for k in groups["candidate"] if k not in observed],
                summaries=summary, comparisons=comparisons, outcomes=sources)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("static", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--prior", type=Path, action="append", default=[], help="audited same-variant answer pack")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--probe", type=Path, help="unverified local IDs combined ledger, frozen cohort only")
    source.add_argument("--campaign", type=Path, action="append", help="one full or gate observation per API")
    args = parser.parse_args()
    raw = args.static.read_bytes()
    require(digest(raw) == STATIC_SHA256, "changed static classification")
    frozen = parse(raw)
    prior, hashes, reference = {}, {}, None
    for file in args.prior:
        data = parse(file.read_bytes())
        validate(data)
        require(data["graph"] == DERIVED, "cross-graph prior")
        for mode, info in data["modes"].items():
            require(mode not in prior, "duplicate prior")
            hashes[mode] = digest(encoded(data))
            prior[mode] = info["outcomes"]
            if mode == "jena":
                reference = data
    runs = ([probe(args.probe, frozen["selection"])] if args.probe else
            [campaign(folder, reference) for folder in args.campaign])
    output = report(frozen, runs, prior)
    output["prior_normalized_sha256"] = hashes
    args.output.mkdir()
    emit(args.output / "classification.json", output)
    for run in runs:
        emit(args.output / (run["mode"] + "-observations.json"), run)
    mismatch = any(pair["mismatch_ids"] for pair in output["comparisons"].values())
    if mismatch:
        raise SystemExit("typed mismatch, see classification.json")
    name = "active.json" if output["suite"] == "full" else "provisional.json"
    emit(args.output / name, output["observed_union"])
    print(output["suite"], len(output["observed_union"]), "observed eligible", len(output["unexpected"]), "unexpected")


if __name__ == "__main__":
    main()
